"""Ways to download a datasheet PDF that a maker's site refuses to plain scripts ([datasheet] download).

Some makers' sites (analog.com, Nexperia in the benchmark of 2026-10-18) answer a script with 403, a bot-check page
or a dropped connection, and give the same link to a browser. PdfStore tries ecadlib's own request first; only a
refusal (refused()) moves on to the next way, in this order:

- headers: plain requests, with a desktop browser's request headers (User-Agent, Accept, Accept-Language, Referer).
- impersonate: curl_cffi (installed with ecadlib), a real Chrome TLS and HTTP/2 fingerprint and
  headers, no browser. Bot managers that check the TLS fingerprint refuse the two above and pass this one.
- browser: Playwright (optional, same extra) driving the Edge or Chrome installed on this machine, headless, in a fresh
  profile (none of your cookies or sign-ins). It opens the site's home page first so the site's own scripts run, then
  the link, and keeps the PDF the browser receives.
- handoff: the link opened in your own browser; the PDF is taken from your Downloads folder when it appears there.
  Only in a run someone is watching (a terminal), never in a benchmark.

None of them solves a CAPTCHA, signs in, reads your browser's cookies or goes through a third-party proxy. Each way
returns what PdfStore._get does: (status, bytes, content-type, final url, error[, response headers])."""
import atexit, concurrent.futures, contextlib, os, re, shutil, sys, threading, time
from pathlib import Path
from urllib.parse import urlparse

import requests

TIERS = ("headers", "impersonate", "browser")          # [datasheet] download = "auto": these, in this order
WAYS = {"plain": "ecadlib's own request", "headers": "a browser's request headers",
        "impersonate": "a Chrome TLS fingerprint (curl_cffi)", "browser": "a headless browser",
        "handoff": "your own browser"}
INSTALL = 'pip install "ecadlib[browser]"'
# What a desktop Chrome sends for a link it opens. Only datasheet PDF downloads that ecadlib's own request was refused
# for ever send it; API calls never do.
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/141.0.0.0 Safari/537.36")
BROWSER_HEADERS = {"User-Agent": BROWSER_UA,
                   "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf,*/*;q=0.8",
                   "Accept-Language": "en-US,en;q=0.9", "Upgrade-Insecure-Requests": "1"}
HEADERS_S = 20                                         # the headers way's wait when a stronger way follows it
REFUSED_STATUS = {401, 403, 405, 406, 418, 429, 451, 503}
# A dropped or reset connection or a timeout: bot managers (Akamai) often answer a script by never answering, or by
# cutting its TLS handshake (Python's TLS looks like no browser's). A TLS or certificate error moves on too: Edge and
# Chrome check a certificate against the system's own store (a company's inspecting proxy) and fetch a missing
# intermediate, and talk to older servers Python's TLS refuses; every way still checks the certificate. A proxy
# refusal (this machine's network), a name that does not resolve, a closed port and a host that never answers the
# connection are the same for every way, so they never move on.
_DROPPED = re.compile(r"ReadTimeout|Timeout|ConnectionError|ChunkedEncodingError|ProtocolError|IncompleteRead|"
                      r"Connection reset|RemoteDisconnected|Connection aborted|too slow|SSLError|SSL:|CERTIFICATE_VERIFY|"
                      r"PDF is cut off", re.I)
_NOT_THE_SITE = re.compile(r"proxy CONNECT refused|ProxyError|NameResolution|getaddrinfo|Name or service not known|"
                           r"nodename nor servname|No address associated|ConnectTimeout|connect timeout|NewConnectionError|"
                           r"Connection refused|ConnectionRefused|ERR_NAME_NOT_RESOLVED|ERR_PROXY|ERR_TUNNEL_CONNECTION|"
                           r"ERR_CERT|ERR_SSL|ERR_CONNECTION_REFUSED|ERR_ADDRESS_UNREACHABLE|ERR_INTERNET_DISCONNECTED", re.I)
_HTML = re.compile(rb"<(!doctype|html)", re.I)
HTML_HEAD = 16384                                     # a page can start with a long prolog of comments and white space
_CHALLENGE = re.compile(rb"Just a moment|cf-chl|challenge-platform|_Incapsula_Resource|Access Denied|"
                        rb"Request unsuccessful|captcha|bot.?(detection|protection)|enable JavaScript|"
                        rb"Reference #\d|akamai|perimeterx|px-captcha|distil", re.I)


def looks_html(data):
    """A web page rather than a PDF: <!doctype or <html within its first HTML_HEAD bytes."""
    return bool(data) and b"%PDF-" not in data[:1024] and bool(_HTML.search(data[:HTML_HEAD]))


def refused(status, data, err, pdf_link=None):
    """True when a download looks refused by the site rather than broken: worth another way. 404 / 410 (no such file)
    and anything this machine's network did (a proxy refusal, a name that does not resolve) never are.
    pdf_link: a function (html bytes) -> a PDF link or None; an HTML answer with no PDF link in it counts as refused
    (a bot-check page, or a product page whose link is written by its scripts)."""
    if err:
        return bool(_DROPPED.search(err)) and not _NOT_THE_SITE.search(err)
    if status in REFUSED_STATUS or 520 <= (status or 0) <= 530:
        return True
    if 200 <= (status or 0) < 300 and not (data or b"").strip():
        return True                                   # an empty 200: how Infineon answers a script (2ED21824S06J)
    if 200 <= (status or 0) < 300 and data and b"%PDF-" not in data[:1024]:
        if looks_html(data):
            return not (pdf_link and pdf_link(data))
        return bool(_CHALLENGE.search(data[:HTML_HEAD]))
    return False


_GONE = re.compile(r"not.?found|page.?not|/404\b|[?&]error=404|/errors?/", re.I)
_SEARCH = re.compile(r"(^|/)search(/|$)", re.I)


def soft_404(url, final):
    """A link the site now sends to its home page, a site search or a not-found page: the file it named is gone, as a
    404 says (5 of the 7 "web pages with no PDF link" of the 2026-10-22 survey: ams, osram, skyworks, onsemi)."""
    if not final or final.split("#")[0] == url.split("#")[0]:
        return False
    u, f = urlparse(url), urlparse(final)
    if not f.path.strip("/") and not f.query and u.path.strip("/"):
        return True
    if _GONE.search(f"{f.path}?{f.query}") and not _GONE.search(f"{u.path}?{u.query}"):
        return True
    return bool(_SEARCH.search(f.path)) and not _SEARCH.search(u.path)


def gone_page(url, status, data, final):
    """An answer that says the link is gone: a web page (no refusal, no bot check) at a home page, a search or a
    not-found page the link now goes to (soft_404). A 403 or a bot-check page there is a refusal: other ways try."""
    return (200 <= (status or 0) < 300 and soft_404(url, final) and looks_html(data)
            and not _CHALLENGE.search(data[:HTML_HEAD]))


def origin(url):
    u = urlparse(url)
    return f"{u.scheme}://{u.netloc}/"


def _err(e):
    """A requests error, short. The cause urllib3 names at the end ("Caused by NameResolutionError") goes first: a
    long link pushes it past the cut, and refused() needs it to tell a dead name from a site that drops scripts."""
    s = str(e)
    m = re.search(r"Tunnel connection failed: ([^'\")]+)", s)
    if m:
        return f"{type(e).__name__}: proxy CONNECT refused ({m.group(1).strip()})"
    c = re.search(r"Caused by (\w+)", s)
    return f"{type(e).__name__}: " + (f"({c.group(1)}) " if c else "") + s[:160]


# ---------------------------------------------------------------- headers: plain requests, a browser's headers
def headers_get(url, session=None, timeout=60):
    from .datasheet import read_capped, DatasheetError, redirect_hooks
    s = session or requests.Session()
    try:
        r = s.get(url, timeout=timeout, allow_redirects=True, stream=True, headers=dict(BROWSER_HEADERS, Referer=origin(url)),
                  **redirect_hooks())
        try:
            data = read_capped(r)
        finally:
            r.close()
    except DatasheetError as e:
        return 0, None, "", url, str(e)
    except (requests.RequestException, requests.packages.urllib3.exceptions.HTTPError) as e:
        return 0, None, "", url, _err(e)
    return r.status_code, data, r.headers.get("content-type", ""), getattr(r, "url", url), None, r.headers


# ---------------------------------------------------------------- impersonate: curl_cffi, Chrome's TLS fingerprint
def impersonate_available():
    try:
        import curl_cffi  # noqa: F401
        return True
    except Exception:
        return False


class Impersonate:
    """One curl_cffi session (cookies kept per site for the run), impersonating the newest Chrome curl_cffi knows."""

    def __init__(self, timeout=60):
        self.timeout, self._s, self._lock = timeout, None, threading.Lock()

    def get(self, url):
        with self._lock:                              # one session for the process: one request at a time
            return self._get(url)

    def _get(self, url):
        from .datasheet import MAX_DOWNLOAD, DOWNLOAD_S, _PUBLIC, public_only, redirect_refused, seconds_left
        cap = getattr(_PUBLIC, "limit", None) or MAX_DOWNLOAD   # (a pin-out file's: datasheet.FILE_MAX)
        try:
            from curl_cffi import requests as cr
        except Exception as e:
            return 0, None, "", url, f"not installed ({type(e).__name__}): {INSTALL}"
        if self._s is None:
            self._s = cr.Session(impersonate="chrome")
        try:
            # each redirect checked before it is followed (datasheet.redirect_refused): a web search's link only to
            # public sites, a BOM link never to this machine or a link-local / cloud-metadata address
            at, public = url, public_only()
            for hop in range(11):
                r = self._s.get(at, timeout=seconds_left(self.timeout), allow_redirects=False, stream=True,
                                headers={"Referer": origin(at)})
                where = 300 <= r.status_code < 400 and r.headers.get("location")
                if not where:
                    break
                r.close()
                if hop == 10:
                    return 0, None, "", url, "too many redirects (10)"
                why = redirect_refused(at, where, public)
                if why:
                    return 0, None, "", url, why
                from urllib.parse import urljoin
                at = urljoin(at, where)
            buf, t0, most = bytearray(), time.monotonic(), seconds_left(DOWNLOAD_S)
            try:
                for chunk in r.iter_content():
                    buf += chunk
                    if len(buf) > cap:
                        break
                    if time.monotonic() - t0 > most:
                        return 0, None, "", url, f"download too slow ({len(buf) >> 10} KB in {most:.0f} s); stopped"
            finally:
                r.close()
        except Exception as e:                        # curl_cffi raises its own RequestException / CurlError
            return 0, None, "", url, f"{type(e).__name__}: {str(e)[:160]}"
        return r.status_code, bytes(buf), r.headers.get("content-type", ""), str(getattr(r, "url", url)), None, r.headers

    def close(self):
        if self._s is not None:
            try:
                self._s.close()
            except Exception:
                pass
            self._s = None


# ---------------------------------------------------------------- browser: Playwright, the installed Edge / Chrome
def playwright_available():
    try:
        import playwright  # noqa: F401
        return True
    except Exception:
        return False


CHANNELS = ("msedge", "chrome", None)                  # None: the Chromium Playwright downloaded (playwright install)


def _runs(cmd):
    """A program that can be started: a path, or a bare name found on PATH (PLAYWRIGHT_NODEJS_PATH=node)."""
    cmd = str(cmd)
    path = cmd if os.path.dirname(cmd) else shutil.which(cmd)
    return bool(path) and os.access(path, os.X_OK)


def pw_proxy(proxy, bypass=None):
    """HTTPS_PROXY as Playwright takes it: Chromium ignores user:password in the server URL, so they go apart."""
    from urllib.parse import urlsplit, unquote
    u = urlsplit(proxy if "://" in proxy else f"http://{proxy}")
    p = {"server": f"{u.scheme}://{u.netloc.rpartition('@')[2]}"}
    if u.username:
        p.update(username=unquote(u.username), password=unquote(u.password or ""))
    if bypass:
        p["bypass"] = bypass
    return p


# fetch() in the page, given up after ms and read up to a cap, kept in the page; _CHUNK_JS reads it out a piece at a
# time as base64 (page.evaluate only carries text, and one 80 MB string through the driver takes minutes).
_FETCH_JS = """async ([u, cap, ms]) => {
  try {
    const r = await fetch(u, {credentials: "include", referrerPolicy: "origin", signal: AbortSignal.timeout(ms)});
    if (+(r.headers.get("content-length") || 0) > cap) return [r.status, "", 0, "larger than " + (cap >> 20) + " MB"];
    const reader = r.body.getReader(), parts = []; let n = 0;
    for (;;) { const {done, value} = await reader.read(); if (done) break;
               n += value.length; if (n > cap) { reader.cancel(); return [r.status, "", 0, "larger than " + (cap >> 20) + " MB"]; }
               parts.push(value); }
    const b = new Uint8Array(n); let o = 0; for (const p of parts) { b.set(p, o); o += p.length; }
    window.__ecadlibPdf = b;
    return [r.status, r.headers.get("content-type") || "", n, null];
  } catch (e) { return [0, "", 0, "the page's fetch failed: " + String(e).slice(0, 160)]; }
}"""
_CHUNK_JS = """([a, z]) => { const b = window.__ecadlibPdf.subarray(a, z); let s = "";
  for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode.apply(null, b.subarray(i, i + 32768));
  return btoa(s); }"""
CHUNK = 2 * 2 ** 20


class _Worker:
    """One daemon thread that runs calls in order: Playwright's sync API must stay on the thread that started it (and
    off an asyncio loop: the web UI). A call that overruns is abandoned with its thread, which never holds up exit."""

    def __init__(self):
        self.q = __import__("queue").Queue()
        threading.Thread(target=self._run, name="ecadlib-browser", daemon=True).start()

    def _run(self):
        while True:
            fn, fut = self.q.get()
            if fn is None:
                return
            try:
                fut.set_result(fn())
            except BaseException as e:                # handed to the caller, which turns it into a note
                fut.set_exception(e)

    def call(self, fn, timeout):
        fut = concurrent.futures.Future()
        self.q.put((fn, fut))
        return fut.result(timeout=timeout)

    def stop(self):
        self.q.put((None, None))


_SPY_LOCK = threading.Lock()


@contextlib.contextmanager
def _driver_started():
    """The process Playwright starts for its driver, caught as it is started: Playwright keeps it in a private place
    that moved between releases (1.64 no longer has connection._transport), and without it a stuck driver cannot be
    stopped. Only a process started on this thread counts, so another thread's subprocess is never taken for it."""
    import asyncio
    found, me = [], threading.get_ident()
    with _SPY_LOCK:
        real = asyncio.create_subprocess_exec

        async def spy(*a, **kw):
            p = await real(*a, **kw)
            if threading.get_ident() == me and not found:
                found.append(p)
            return p
        asyncio.create_subprocess_exec = spy
        try:
            yield found
        finally:
            asyncio.create_subprocess_exec = real


class _State:
    """One launched browser: its own, so a stuck call on an abandoned worker never touches the next one."""

    def __init__(self):
        self.pw = self.browser = self.ctx = self.why = self.engine = self.pid = self.proc = self.route = None
        self.warm, self.public = set(), getattr(self, "public", False)   # (kept when a dead browser is started again)
        self.limit = None                             # the bytes a call reads at most (None: MAX_DOWNLOAD)
        self.leftover = []                            # pages to close once the call's answer has gone back
        self.own, self.opening = set(), False        # the pages get() opened itself; True while it opens one


ROUTE_VERDICT_S = 300                                  # how long the browser keeps one host's verdict


def route_check(s, clock=time.monotonic):
    """The browser's request handler: every request of a page (its scripts, images, frames) is checked by
    datasheet.unsafe_download, which looks the host name up. A page makes dozens of requests to one host, so the
    verdict is kept per (scheme, host, port, public) for ROUTE_VERDICT_S: one blocking lookup per host, not per request.
    It changes nothing the check could catch: the lookup here was never the one the browser makes (DNS rebinding is
    out of its reach either way), and the rest of the check reads only the scheme, the host and the port."""
    from urllib.parse import urlsplit
    from . import datasheet as D
    seen = {}

    def refused(url):
        try:
            u = urlsplit(url)
            key = (u.scheme.lower(), (u.hostname or "").lower(), u.port, bool(s.public))
        except ValueError:
            key = None
        hit = seen.get(key) if key and key[1] else None
        now = clock()
        if hit and now - hit[1] < ROUTE_VERDICT_S:
            bad = hit[0]
        else:
            bad = bool(D.unsafe_download(url, s.public))
            if key and key[1]:
                seen[key] = (bad, now)
        return bad

    def stray(request):
        """A request of a page get() did not open (a popup: window.open, a target=_blank link a script clicks).
        Nothing is ever read from such a page, and its redirect hops are outside hop_guard, so it requests nothing
        (second review 2026-11-23, I3). A request with no page (a worker of the browser itself) is judged as before."""
        try:
            return request.frame.page not in s.own
        except Exception:                             # no page yet (a popup's first request), or a service worker's
            try:
                return request.service_worker is None
            except Exception:
                return True

    def check(route):
        route.abort() if stray(route.request) or refused(route.request.url) else route.continue_()
    check.refused = refused                            # the same verdicts for the redirect hops (hop_guard)
    return check


def hop_guard(page, refused):
    """The redirect hops of a page's requests, checked before they are sent (review 2026-11-23, 2.8). Playwright calls
    a route handler for a request's first address only: when a site answered 302 to http://127.0.0.1:... or the
    cloud metadata address, the browser made that request unchecked (the answer was dropped afterwards, the request
    was already made). Chrome's own request interception (CDP Fetch) pauses every hop, so each is held to `refused`
    (route_check's verdict) and a refused one fails as a blocked request. Only http(s) is judged here: the browser
    itself refuses a redirect to file: and the like.
    This session sees the page's own process. The browser is started so that every frame of the page lives in it
    (GUARD_ARGS: no separate process for a frame of another site), and a page the site opens by itself requests
    nothing at all (route_check, Browser._start): otherwise their hops went unchecked (second review, I3)."""
    cdp = page.context.new_cdp_session(page)

    def paused(ev):
        rid = ev.get("requestId")
        try:
            url = ev["request"]["url"]
            bad = url.split(":", 1)[0].lower() in ("http", "https") and refused(url)
        except Exception:                             # an event this code cannot read: not let through
            bad = True
        try:
            if bad:
                cdp.send("Fetch.failRequest", {"requestId": rid, "errorReason": "BlockedByClient"})
            else:
                cdp.send("Fetch.continueRequest", {"requestId": rid})
        except Exception:                             # the page went away meanwhile
            pass
    cdp.on("Fetch.requestPaused", paused)
    cdp.send("Fetch.enable", {"patterns": [{"urlPattern": "*"}]})
    return cdp


# Started with these so that hop_guard sees every request of a page: frames of other sites stay in the page's own
# process (the browser is used for one page at a time, with no sign-in and no stored data, so nothing is given up),
# and the headless shell opens no popup window at all.
GUARD_ARGS = ["--disable-features=IsolateOrigins,site-per-process", "--disable-site-isolation-trials",
              "--block-new-web-contents"]


ISOLATED = ("keeps frames of other sites in processes of their own (a policy on this computer overrides ecadlib's "
            "settings), so a datasheet page could reach this computer's own services through one")


def frames_stay_in_page(browser, tries=2):
    """Did GUARD_ARGS take? hop_guard sees the redirects of the page's own process only. On a managed computer the
    SitePerProcess / IsolateOrigins policies beat command-line flags, and installed Chrome or Edge then puts a frame of
    another site in a process of its own, whose redirect hops go unchecked (review 2026-11-25 F7). A page with a
    frame of another site is made up in a throwaway context (no request leaves the browser) and the page's own
    session must see that frame. -> True when it does, False when the frame has a process of its own, None when the
    probe itself failed twice (then it is not known, and the browser is not used either)."""
    page_html = '<iframe src="https://frame-probe.invalid/f"></iframe>'

    def answer(route):
        try:
            route.fulfill(status=200, content_type="text/html",
                          body=page_html if "page-probe" in route.request.url else "frame")
        except Exception:
            pass
    for _ in range(tries):
        ctx = None
        try:
            ctx = browser.new_context()
            ctx.route("**/*", answer)
            page = ctx.new_page()
            page.goto("https://page-probe.invalid/", wait_until="load", timeout=10000)
            if len(page.frames) < 2:
                continue
            tree = ctx.new_cdp_session(page).send("Page.getFrameTree")
            return bool(tree.get("frameTree", {}).get("childFrames"))
        except Exception:
            continue
        finally:
            if ctx is not None:
                with contextlib.suppress(Exception):
                    ctx.close()
    return None


class Browser:
    """A headless browser for the whole run (one per process: shared()), started on first use and closed at exit.
    Every call runs on one worker thread of its own; a call that overruns (a site that stops sending) is given up,
    and the next call starts a new browser. Requests to this machine, link-local or other non-routable addresses
    (the datasheet.unsafe_download rule) are blocked inside the browser too; allow_local is for tests."""

    def __init__(self, timeout=45, settle=2.5, challenge_s=12, executable=None, allow_local=False):
        self.timeout, self.settle, self.challenge_s, self.allow_local = timeout, settle, challenge_s, allow_local
        self.executable = executable or os.environ.get("ECADLIB_BROWSER") or None
        self.limit = timeout * 3 + 30                # the most one call may take, warm-up and challenge included
        self.close_s = 10                             # the most closing its page may take (get(), _tidy)
        self._lock, self._worker, self._s = threading.Lock(), _Worker(), _State()
        atexit.register(self.close)

    @property
    def engine(self):
        return self._s.engine

    # -- on the worker thread
    def _start(self, s):
        if s.browser is not None and not s.browser.is_connected():
            self._close(s)                            # it died (a crash, an update): a new one
            s.__init__()
        if s.ctx is not None or s.why:
            return
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            s.why = f"not installed ({type(e).__name__}): {INSTALL}"
            return
        try:                                          # a driver that is not there: say so, without starting it
            from playwright._impl._driver import compute_driver_executable
            exe = compute_driver_executable()
            if not _runs(exe[0] if isinstance(exe, (tuple, list)) else exe):
                s.why = f"could not start a browser: Playwright's driver is missing ({INSTALL})"
                return
        except Exception:                             # (a private helper: when it moves, just start)
            pass
        try:
            with _driver_started() as started:        # the driver's process, to stop it if a call never returns
                s.pw = sync_playwright().start()
            s.proc = started[0] if started else None
            s.pid = getattr(s.proc, "pid", None)
            proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
            bypass = os.environ.get("NO_PROXY") or os.environ.get("no_proxy")
            tried = []
            for ch in ((None,) if self.executable else CHANNELS):
                kw = {"headless": True, "args": ["--disable-blink-features=AutomationControlled"]   # no navigator.webdriver
                      + ([] if self.allow_local else GUARD_ARGS)}
                if self.executable:
                    kw["executable_path"] = self.executable
                elif ch:
                    kw["channel"] = ch
                if proxy:                             # as requests does: HTTPS_PROXY, minus NO_PROXY
                    kw["proxy"] = pw_proxy(proxy, bypass)
                try:
                    b = s.pw.chromium.launch(**kw)
                except Exception as e:
                    tried.append(f"{ch or 'chromium'}: {str(e).splitlines()[0][:80]}")
                    continue
                shared = True if self.allow_local else frames_stay_in_page(b)
                if not shared:                                    # a policy keeps frames of other sites apart:
                    with contextlib.suppress(Exception):          # hop_guard would not see their redirects
                        b.close()
                    tried.append(f"{ch or 'chromium'}: " + (ISOLATED if shared is False else
                                 "could not check that frames of other sites stay in the page"))
                    continue
                s.browser, s.engine = b, self.executable or ch or "chromium"
                break
            if s.browser is None:
                s.why = "no browser to drive (" + "; ".join(tried) + "): " + (
                    "run `playwright install chromium` (Playwright's own Chromium does not follow Chrome's or Edge's "
                    "policies)" if any(ISOLATED in t for t in tried) else
                    "install Edge or Chrome, or run `playwright install chromium`")
                self._close(s)
                return
            try:                                      # a headless browser says "HeadlessChrome": say Chrome, as it is
                probe = s.browser.new_page()
                ua = probe.evaluate("navigator.userAgent").replace("HeadlessChrome", "Chrome")
                probe.close()
            except Exception:
                ua = BROWSER_UA
            # no downloads: the browser stops its own copy of a PDF at once, as the page fetches it (two copies would
            # halve the speed; cancelling a download once it started came too late on Windows)
            s.ctx = s.browser.new_context(accept_downloads=False, user_agent=ua, locale="en-US",
                                          viewport={"width": 1366, "height": 768})
            if not self.allow_local:
                s.route = route_check(s)
                s.ctx.route("**/*", s.route)

                def unasked(page):                    # a page the site opened: closed (its requests are refused)
                    if not s.opening:
                        try:
                            page.close()
                        except Exception:
                            pass
                s.ctx.on("page", unasked)
        except Exception as e:                        # the driver cannot run (a broken install, a frozen build)
            self._close(s)
            s.why = f"could not start a browser ({type(e).__name__}: {str(e).splitlines()[0][:120] if str(e) else ''})"

    def _get(self, url, s):
        from playwright.sync_api import Error as PWError
        self._start(s)
        if s.why:
            return 0, None, "", url, s.why
        from .datasheet import MAX_DOWNLOAD, is_pdf
        for left in list(s.ctx.pages) if s.route is not None else []:   # a page a site opened after the last call
            try:                                                        # returned (it could request nothing)
                left.close()
            except Exception:
                pass
        s.opening = True
        try:
            try:
                page = s.ctx.new_page()
            except Exception:                         # the driver or the browser died between calls: start again
                self._close(s)
                s.__init__()
                self._start(s)
                if s.why:
                    return 0, None, "", url, s.why
                s.opening = True
                page = s.ctx.new_page()
        finally:
            s.opening = False
        s.own = {page}
        if s.route is not None:                       # where requests are checked (_start: not allow_local), every
            try:                                      # redirect hop is too; a browser that cannot be watched is not used
                hop_guard(page, s.route.refused)
            except Exception as e:
                try:
                    page.close()
                except Exception:
                    pass
                return 0, None, "", url, f"browser: its redirects cannot be checked ({type(e).__name__}); not used"
        pdfs, downloads, nav = [], [], {}

        def on_response(r):
            try:
                if r.request.is_navigation_request() and r.frame == page.main_frame:
                    nav["last"] = r                   # the page's own document, after any redirect or reload
                    # only the link's own answer: a PDF the page embeds (an iframe / object / preload of a RoHS
                    # declaration or a PCN) is not it; the page goes back as HTML and pdf_link chooses among its links
                    if "pdf" in (r.headers or {}).get("content-type", "").lower():
                        pdfs.append(r)
            except Exception:
                pass

        page.on("response", on_response)
        page.on("download", lambda d: downloads.append(d))   # (only its link: the context lets no download happen)
        try:
            host = urlparse(url).netloc
            if host not in s.warm:                    # the site's own scripts (bot checks) run on its home page first
                s.warm.add(host)
                try:
                    page.goto(origin(url), wait_until="domcontentloaded", timeout=self.timeout * 1000)
                    page.wait_for_timeout(self.settle * 1000)
                except PWError:
                    pass
                pdfs.clear()
                nav.clear()
            nav_err = None
            try:
                page.goto(url, wait_until="load", timeout=self.timeout * 1000)
            except PWError as e:                      # "Download is starting": the PDF went to a download
                nav_err = str(e).splitlines()[0][:160]
            t0 = time.monotonic()
            while True:
                waited = time.monotonic() - t0
                target = downloads[-1].url if downloads else None
                for r in reversed(pdfs if target is None else []):
                    if nav_err:                       # it never finished loading: its body may never come
                        target = r.url
                        break
                    try:                              # too big to hold: the capped fetch says so (MAX_DOWNLOAD)
                        size = int((r.headers or {}).get("content-length") or 0)
                    except ValueError:
                        size = 0
                    if size > (s.limit or MAX_DOWNLOAD):
                        target = r.url
                        break
                    try:
                        body = r.body()
                    except PWError:                   # its body went to a download
                        target = r.url
                        break
                    if len(body or b"") > (s.limit or MAX_DOWNLOAD):   # no length sent: refused once read, as a
                        return 0, None, "", url, f"larger than {(s.limit or MAX_DOWNLOAD) >> 20} MB"   # download is
                    if is_pdf(body):
                        return r.status, body, r.headers.get("content-type", ""), r.url, None
                    target = r.url                    # Chrome's PDF viewer hands back its own page instead
                    break
                if target is None and nav_err and "Download is starting" in nav_err:
                    if waited < self.timeout:         # the download event comes a little after the response
                        page.wait_for_timeout(250)
                        continue
                    return 0, None, "", url, f"the browser's download did not start in {self.timeout} s"
                if target is not None:                # fetched again by the page: a time limit and a size cap, no file
                    return self._fetch_in_page(page, target, s.limit)
                resp = nav.get("last")
                if resp is None:
                    if waited < self.timeout and nav_err is None:
                        page.wait_for_timeout(250)
                        continue
                    return 0, None, "", url, f"the browser could not open it ({nav_err or 'no response'})"
                try:
                    html = page.content().encode("utf-8")
                except PWError:
                    html = b""
                if waited < self.challenge_s and (resp.status in REFUSED_STATUS or _CHALLENGE.search(html[:4096])):
                    page.wait_for_timeout(500)        # a bot-check page runs its own script, then reloads itself
                    continue
                return resp.status, html, (resp.headers or {}).get("content-type", "text/html"), page.url, None
        except PWError as e:
            return 0, None, "", url, f"browser: {str(e).splitlines()[0][:160]}"
        finally:
            try:                                      # Edge 151+ never closes a page left on its error page
                page.goto("about:blank", timeout=1500)
            except Exception:
                pass
            s.leftover.append(page)                   # closed by get() after this answer is handed back (_tidy)

    def _fetch_in_page(self, page, url, cap=None):
        """The PDF fetched again by the page itself: the same browser, cookies and TLS, with a time limit and
        MAX_DOWNLOAD as ecadlib's own request has. A fetch must come from the PDF's own site, so the page first moves
        to a blank page of that site, made here (the site's home page may redirect elsewhere, or to another site);
        leaving the page also stops its own copy of the PDF (a PDF viewer), which would halve the fetch's speed."""
        import base64
        from playwright.sync_api import Error as PWError
        from .datasheet import MAX_DOWNLOAD, DOWNLOAD_S
        limit = min(self.timeout * 2, DOWNLOAD_S)
        deadline = time.monotonic() + limit
        blank = origin(url) + "__ecadlib_blank__"
        cdp = None
        try:                                          # a site's service worker would answer the blank page itself
            cdp = page.context.new_cdp_session(page)
            cdp.send("Network.enable")
            cdp.send("Network.setBypassServiceWorker", {"bypass": True})
        except Exception:                             # (then the check below says so)
            pass
        page.route(blank, lambda r: r.fulfill(status=200, content_type="text/html", body="<!doctype html><title></title>"))
        try:
            page.goto(blank, wait_until="load", timeout=self.timeout * 1000)
        except PWError as e:
            return 0, None, "", url, f"browser: {str(e).splitlines()[0][:160]}"
        finally:
            try:
                page.unroute(blank)
            except PWError:
                pass
            try:                                      # (the page stays outside the worker; the PDF is not kept twice)
                cdp and cdp.detach()
            except Exception:
                pass
        if not urlparse(page.url).path.endswith("__ecadlib_blank__"):
            return 0, None, "", url, f"browser: the page went to {page.url[:120]} instead of a blank one"
        try:
            status, ctype, n, err = page.evaluate(_FETCH_JS, [url, cap or MAX_DOWNLOAD, int(limit * 1000)])
            if err:
                return 0, None, "", url, err
            buf = bytearray()
            for i in range(0, n, CHUNK):
                if time.monotonic() > deadline:
                    return 0, None, "", url, f"download too slow ({len(buf) >> 10} KB in {limit:g} s); stopped"
                buf += base64.b64decode(page.evaluate(_CHUNK_JS, [i, min(i + CHUNK, n)]))
        except PWError as e:
            return 0, None, "", url, f"browser: {str(e).splitlines()[0][:160]}"
        finally:
            try:
                page.evaluate("() => { delete window.__ecadlibPdf; }")
            except PWError:
                pass
        return status, bytes(buf), ctype, url, None

    def _tidy(self, s):
        """Close the pages the last call left. page.close() has no time limit and Edge 151+ on Windows sometimes never
        closes a page (seen once in ~50 CI runs): get() runs this under close_s of its own, after the answer."""
        while s.leftover:
            page = s.leftover.pop()
            try:
                page.close()
            except Exception:
                pass

    def _close(self, s):
        # a driver whose process is gone answers nothing: asking its context or browser to close would wait for ever
        # (the call then ran out its whole time limit and the datasheet was given up), so they are only let go
        gone = getattr(s.proc, "returncode", None) is not None
        for x in (s.ctx, s.browser):
            try:
                x and not gone and x.close()
            except Exception:
                pass
        try:
            s.pw and s.pw.stop()
        except Exception:
            pass
        s.pw = s.browser = s.ctx = None

    # -- from any thread
    def get(self, url):
        from .datasheet import public_only
        limit = self.limit
        with self._lock:                              # one page at a time
            if self._worker is None:                  # closed: open again
                self._worker, self._s = _Worker(), _State()
            s = self._s
            s.public = public_only()                  # (the worker thread's route check: a web search's link)
            from .datasheet import _PUBLIC
            s.limit = getattr(_PUBLIC, "limit", None)   # (and the size a pin-out file may be: datasheet.FILE_MAX)
            try:
                got = self._worker.call(lambda: self._get(url, s), limit)
            except concurrent.futures.TimeoutError:   # stuck (a site that stopped sending): a new worker and browser
                self._abandon()
                return 0, None, "", url, f"the browser did not finish in {limit} s"
            except Exception as e:                    # a browser that died under the call: started again next time
                self._abandon()
                return 0, None, "", url, f"browser: {type(e).__name__}: {(str(e).splitlines() or [''])[0][:160]}"
            try:                                      # the page it used: a page that will not close takes its browser
                self._worker.call(lambda: self._tidy(s), self.close_s)
            except Exception:                         # with it (a new one next call); the answer is kept either way
                self._abandon()
            return got

    def _abandon(self):
        """Leave the current worker and browser: closed once its call returns; its driver (and with it the
        browser) stopped now, which also ends a call that would never return. The next call starts afresh."""
        w, s = self._worker, self._s
        self._worker, self._s = _Worker(), _State()
        w.q.put((lambda: self._close(s), concurrent.futures.Future()))
        w.stop()
        if s.pid:
            try:
                import signal
                os.kill(s.pid, getattr(signal, "SIGKILL", signal.SIGTERM))
            except Exception:
                pass

    def close(self):
        w, s, self._worker = self._worker, self._s, None
        if w is None:                                 # closed already (atexit after a close)
            return
        try:
            w.call(lambda: self._close(s), 15)
        except Exception:
            pass
        w.stop()


_SHARED, _SHARED_LOCK = {}, threading.Lock()


def shared(name):
    """The run's one Impersonate or Browser (a headless browser is heavy: every reader in the process uses this one)."""
    with _SHARED_LOCK:
        if name not in _SHARED:
            _SHARED[name] = Impersonate() if name == "impersonate" else Browser()
        return _SHARED[name]


# ---------------------------------------------------------------- handoff: your own browser, your Downloads folder
PARTIAL = (".crdownload", ".part", ".partial", ".download", ".tmp")


def downloads_dir(configured=""):
    """[datasheet] downloads_folder, else the system Downloads folder (on Windows the one Explorer uses, which may
    be moved, e.g. into OneDrive), else ~/Downloads."""
    if str(configured or "").strip():
        return Path(os.path.expandvars(str(configured))).expanduser()
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                v, _ = winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")
                return Path(os.path.expandvars(v))
        except OSError:
            pass
    elif sys.platform != "darwin":                    # Linux: the XDG folder the browsers save to (~/Téléchargements)
        xdg = os.environ.get("XDG_DOWNLOAD_DIR")
        if not xdg:
            try:
                dirs = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "user-dirs.dirs"
                m = re.search(r'^XDG_DOWNLOAD_DIR="?([^"\n]+)"?', dirs.read_text(encoding="utf-8", errors="replace"), re.M)
                xdg = m.group(1).replace("$HOME", str(Path.home())) if m else None
            except OSError:
                xdg = None
        if xdg and Path(xdg).is_dir():
            return Path(xdg)
    return Path.home() / "Downloads"


def gui(environ=None, platform=None):
    """A desktop to open a browser on: Windows or macOS (not over SSH: it would open on a screen nobody here sees),
    or an X11 / Wayland display (ssh -X included)."""
    env = os.environ if environ is None else environ
    if (platform or sys.platform) in ("win32", "darwin", "cygwin"):
        return not (env.get("SSH_CONNECTION") or env.get("SSH_TTY"))
    return bool(env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"))


CONSOLE = ("www-browser", "links", "links2", "elinks", "lynx", "w3m", "browsh")


def window_browsers():
    """webbrowser's choices here, in its order, less console browsers (they would take over this terminal while the
    hand-off waits for a file nobody can save). One it does not know by name (BROWSER=google-chrome-stable) runs in
    the background, as a browser with a window does: webbrowser would wait for it to exit."""
    import webbrowser
    try:
        webbrowser.get()                              # (reads BROWSER and finds the installed browsers)
    except webbrowser.Error:
        return []
    found = []
    for name in list(getattr(webbrowser, "_tryorder", None) or []):
        try:
            b = webbrowser.get(name)
        except webbrowser.Error:
            continue
        cmd = Path(str(getattr(b, "name", "") or "")).name.lower().removesuffix(".exe")
        if cmd in CONSOLE or isinstance(b, getattr(webbrowser, "Elinks", ())):
            continue
        if type(b) is webbrowser.GenericBrowser:
            b = webbrowser.BackgroundBrowser([b.name] + list(b.args))
        found.append(b)
    return found


def desktop_browser():
    """What opens a link in a browser window here (each of webbrowser's choices in turn), or None: no desktop, or
    only console browsers."""
    found = window_browsers() if gui() else []
    if not found:
        return None

    def open_url(url):
        for b in found:
            try:
                if b.open(url):
                    return True
            except Exception:
                continue
        return False
    return open_url


def interactive(stdin=None, stdout=None, environ=None, stderr=None):
    """A person is watching this run: stdin, stdout and stderr (where the hand-off says what to save) are a terminal,
    it is not CI, and this is the program's main thread (a web UI or server started from a terminal handles its
    requests on other threads)."""
    env = os.environ if environ is None else environ
    if env.get("CI") or env.get("ECADLIB_NO_HANDOFF") or threading.current_thread() is not threading.main_thread():
        return False
    try:
        return bool((stdin or sys.stdin).isatty() and (stdout or sys.stdout).isatty() and (stderr or sys.stderr).isatty())
    except (AttributeError, ValueError):
        return False


def _key(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def names_part(data, part, pages=3):
    """True when the first pages' text names the part (its MPN, or its first 4+ characters as a family name)."""
    key = _key(part)
    if len(key) < 3:
        return False
    try:
        import io, pypdf
        rd = pypdf.PdfReader(io.BytesIO(data))
        text = _key(" ".join((p.extract_text() or "") for p in rd.pages[:pages]))
    except Exception:
        return False
    if key in text:
        return True
    base = re.match(r"[A-Z]+\d+", key)                # LTM4671IY#PBF -> LTM4671
    return bool(base and len(base.group(0)) >= 4 and base.group(0) in text)


# a link's file name that says nothing of the document (…/download?fileId=…, …/view.jsp): never a match by itself
GENERIC_STEMS = {"DOWNLOAD", "DOWNLOADS", "DOWNLOADFILE", "FILEDOWNLOAD", "DATASHEET", "DATASHEETS", "VIEW",
                 "VIEWDOCUMENT", "VIEWER", "FILE", "FILES", "PDF", "GETFILE", "GETPDF", "GETDOCUMENT", "GETDATASHEET",
                 "DOCUMENT", "DOCUMENTS", "DOC", "DOCS", "INDEX", "GET", "DL", "SHOW", "OPEN", "ATTACHMENT", "CONTENT",
                 "ASSET", "ASSETS", "MEDIA", "RESOURCE", "DGDL", "LIT", "DS", "PRODUCT"}


class Handoff:
    """Open a refused link in the person's own browser and take the PDF from their Downloads folder.

    A new .pdf there (not one that was there before, not a partial download) is taken when its name matches the
    link's file name (a generic one, GENERIC_STEMS, never) or the part number, or its text names the part, and its
    first pages do not name another part instead (datasheet.mentions_part); anything else is left alone and never
    kept, so an unrelated download is never read as this part's datasheet. The file stays where it is (it is the person's); its bytes are
    kept in ecadlib's datasheet cache under the link, so the next run needs no browser. datasheet_folder: [datasheet]
    folder, where the person is told to save a PDF no browser could fetch here."""

    def __init__(self, folder=None, wait_s=180, say=None, open_url=None, poll=1.0, sleep=None, clock=None,
                 datasheet_folder=None):
        self.folder = Path(folder) if folder else downloads_dir()
        self.datasheet_folder = str(datasheet_folder or "").strip()
        self.wait_s, self.poll = wait_s, poll
        self.say = say or (lambda m: print(m, file=sys.stderr, flush=True))
        self.open_url = open_url
        self.sleep, self.clock = sleep or time.sleep, clock or time.monotonic
        self.lock, self.tried, self.gone = threading.Lock(), set(), False

    def _pdfs(self):
        try:
            return {p: p.stat() for p in self.folder.iterdir()
                    if p.is_file() and p.suffix.lower() == ".pdf" and not p.name.lower().endswith(PARTIAL)}
        except OSError:
            return {}

    def save_where(self, part):
        """Where to save a part's PDF by hand, and how to read it alone. This goes to the terminal only (never kept),
        so it may show the folder's path: the person is at this machine."""
        from .datasheet import folder_file_name, folder_problem, part_arg
        name, note = folder_file_name(part), folder_problem(self.datasheet_folder)
        if self.datasheet_folder:
            try:
                where = str(Path(self.datasheet_folder).expanduser())
            except RuntimeError:                      # '~nosuchuser/x': as written (ecadlib doctor says what is wrong)
                where = self.datasheet_folder
            how = (f"fix folder under [datasheet] in ecadlib.toml: {note} ({where}); save it there as {name} and run "
                   "again" if note else f"save it as {name} in your [datasheet] folder ({where}) and run again")
        else:
            how = f"set folder under [datasheet] in ecadlib.toml to a folder, save it there as {name} and run again"
        return f"{how} (or read it alone with `ecadlib datasheet FILE.pdf --part {part_arg(part or 'MPN')}`)"

    def get(self, url, part=None):
        from .datasheet import MENTION_PAGES, is_pdf, mentions_part
        from .ds_route import page_texts
        if not self.folder.is_dir():                  # (no path in what is returned: it is kept in the part's record)
            return 0, None, "", url, "your Downloads folder was not found (set [datasheet] downloads_folder)"
        try:
            with os.scandir(self.folder) as it:
                next(it, None)
        except OSError as e:                          # macOS: this terminal was not allowed to read Downloads
            return 0, None, "", url, (f"cannot read your Downloads folder ({type(e).__name__}): allow this terminal to "
                                      "read it (macOS: System Settings > Privacy & Security > Files and Folders) or set "
                                      "[datasheet] downloads_folder")
        if self.gone:
            return 0, None, "", url, "not opened in your browser: an earlier one got no PDF in time (nobody watching?)"
        same = url.split("://", 1)[-1].split("#")[0]
        if same in self.tried:                        # http and https of one link: asked once
            return 0, None, "", url, "already opened in your browser this run"
        self.tried.add(same)
        with self.lock:                               # one link at a time: each new file belongs to one request
            before = {p: (s.st_size, s.st_mtime) for p, s in self._pdfs().items()}
            stem = _key(Path(urlparse(url).path).stem)
            opener = self.open_url or desktop_browser() or (lambda u: False)
            try:
                ok = opener(url)
            except Exception as e:
                return 0, None, "", url, f"could not open your browser ({type(e).__name__}: {e})"
            if ok is False:                           # no browser here (SSH, a container): nothing can arrive
                self.say(f"  The site refused ecadlib's download of {part or 'this datasheet'}, and no browser could be "
                         f"opened here. Download it yourself:\n    {url}\n  then {self.save_where(part)}.")
                return 0, None, "", url, "no browser could be opened here"
            self.say(f"  The site refused ecadlib's download of {part or 'this datasheet'}; it is open in your browser:\n"
                     f"    {url}\n  Save the PDF to {self.folder} (if it opens in the browser, use its Download button).\n"
                     f"  Waiting up to {self.wait_s:g} s for it ...")
            end, sizes, others = self.clock() + self.wait_s, {}, set()
            while self.clock() < end:
                for p, s in self._pdfs().items():
                    seen = (p, s.st_size, s.st_mtime)  # a file looked at once is looked at again when it changes
                    if before.get(p) == (s.st_size, s.st_mtime) or seen in others or not s.st_size:
                        continue                      # (Firefox writes an empty file first, then renames over it)
                    if sizes.get(p) != s.st_size:     # still being written: look again next time
                        sizes[p] = s.st_size
                        continue
                    try:
                        data = p.read_bytes()
                    except OSError:
                        continue
                    if not is_pdf(data):
                        others.add(seen)
                        continue
                    k, pk = _key(p.stem), _key(part)
                    ok = bool(stem and stem not in GENERIC_STEMS and (k == stem or (len(stem) >= 4 and k.startswith(stem)))
                              or (len(pk) >= 4 and pk in k) or (part and names_part(data, part)))
                    if ok and part:                   # named for it, yet its pages name another part: not its PDF
                        ok = mentions_part(page_texts(data, MENTION_PAGES), part) is not False
                    if ok:
                        self.say(f"  Got {p.name} ({len(data) >> 10} KB).")
                        return 200, data, "application/pdf", url, None, {"x-ecadlib-file": p.name}
                    others.add(seen)
                    self.say(f"  {p.name} is not named for {part or 'this link'} and does not mention it; left alone.")
                self.sleep(self.poll)
            self.gone = True
            return 0, None, "", url, f"no PDF for it appeared in your Downloads folder within {self.wait_s:g} s"
