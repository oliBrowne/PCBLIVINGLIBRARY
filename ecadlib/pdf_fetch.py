"""Ways to download a datasheet PDF that a maker's site refuses to plain scripts ([datasheet] download).

Some makers' sites (analog.com, Nexperia in the benchmark of 2026-10-18) answer a script with 403, a bot-check page
or a dropped connection, and give the same link to a browser. PdfStore tries ecadlib's own request first; only a
refusal (refused()) moves on to the next way, in this order:

- headers: plain requests, with a desktop browser's request headers (User-Agent, Accept, Accept-Language, Referer).
- impersonate: curl_cffi (installed with ecadlib), a real Chrome TLS and HTTP/2 fingerprint and
  headers, no browser. Bot managers that check the TLS fingerprint refuse the two above and pass this one.
- handoff: the link opened in your own browser; the PDF is taken from your Downloads folder when it appears there.
  Only in a run someone is watching (a terminal), never in a benchmark.

None of them solves a CAPTCHA, signs in, reads your browser's cookies or goes through a third-party proxy. Each way
returns what PdfStore._get does: (status, bytes, content-type, final url, error[, response headers])."""
import os, re, sys, threading, time
from pathlib import Path
from urllib.parse import urlparse

import requests

TIERS = ("headers", "impersonate")                     # [datasheet] download = "auto": these, in this order
WAYS = {"plain": "ecadlib's own request", "headers": "a browser's request headers",
        "impersonate": "a Chrome TLS fingerprint (curl_cffi)", "handoff": "your own browser"}
INSTALL = "pip install curl_cffi"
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
                           r"Connection refused|ConnectionRefused", re.I)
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


_SHARED, _SHARED_LOCK = None, threading.Lock()


def shared():
    """The run's one Impersonate: every reader in the process uses its session."""
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            _SHARED = Impersonate()
        return _SHARED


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
