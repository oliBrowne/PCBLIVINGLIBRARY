"""Tiny disk-cached, per-host rate-limited HTTP client on top of requests.

Responses are stored as JSON files keyed by sha256(method, url, body). Only 2xx/404
responses are cached (not a 2xx whose JSON body is an `errors` list); network errors are returned (not raised) so callers can
report "source unreachable" instead of crashing. Downloaded bodies are treated as
untrusted data: they are only ever parsed as JSON/text, never executed."""
import contextlib, hashlib, json, os, re, threading, time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import requests

from . import fsutil

UA = "ecad-librarian-prototype/0.1 (+https://github.com/; contact: maintainers)"


class Response:
    def __init__(self, status, text, from_cache=False, error=None, headers=None):
        self.status, self.text, self.from_cache, self.error = status, text, from_cache, error
        self.headers = headers or {}       # a live answer's headers (Retry-After); a cached one keeps none

    @property
    def ok(self):
        return self.error is None and 200 <= self.status < 300

    def json(self):
        return json.loads(self.text)


SECRET_Q = re.compile(r"(api[_-]?key|key|token|secret|password|signature|sig|client[_-]?secret|access[_-]?token)$", re.I)


VARY_H = re.compile(r"locale|currency|language", re.I)


_ERRORS = re.compile(r'"[eE]rrors"\s*:\s*[\[{"]')


def error_body(text):
    """True for a 2xx JSON answer that is really an error: GraphQL `errors` (Nexar: bad token, quota, a field the plan
    does not include) or Mouser's `Errors` list (bad API key, daily limit). It is not cached: the key or the quota
    may be fixed by the next run, and a cached error would come back for the whole TTL."""
    if not _ERRORS.search(text[:65536]):
        return False
    try:
        d = json.loads(text)
    except ValueError:
        return False
    return isinstance(d, dict) and bool(d.get("errors") or d.get("Errors"))


_HTML = re.compile(r"\s*(?:<!doctype\s+html|<html[\s>])", re.I)
DATA_EXT = {"json", "kicad_mod", "kicad_sym", "lib", "dcm", "csv", "txt", "xml", "step", "stp", "wrl", "gz"}
DATA_HOSTS = {"modules.easyeda.com"}          # data only, at paths with no extension (easyeda_3d.STEP_URL: /<key>/<uuid>)


def page_not_data(url, text):
    """True for an HTML page answering a URL that serves data (an API, a raw library file): a captive portal or proxy
    block page sent with HTTP 200. It is not cached, so the next run, on a working network, asks again."""
    if not _HTML.match(text[:512]):
        return False
    u = urlparse(url)
    last = u.path.rsplit("/", 1)[-1]
    ext = last.rpartition(".")[2].lower() if "." in last else ""
    return (u.netloc.lower().startswith("api.") or u.netloc.lower() in DATA_HOSTS or "/api/" in u.path + "/" or u.path.endswith("/graphql")
            or "/-/raw/" in u.path or ext in DATA_EXT)


def api_url(url):
    """An API (JSON) endpoint: api.<host>, /api/, /graphql or a .json file. An HTML 404 there is a proxy or captive
    portal's page, never the API's own answer. A raw library file (GitLab /-/raw/, .kicad_mod, .step) is not one: its
    host answers a missing file with its own HTML 404 page, a real "not there" that is cached (R-FX13-3).
    A DATA_HOSTS host (EasyEDA's model host) serves only data too: an HTML 404 there is a portal's (R-FX16-5)."""
    u = urlparse(url)
    host, path = u.netloc.lower(), u.path.lower()
    return host.startswith("api.") or host in DATA_HOSTS or "/api/" in path + "/" or path.endswith("/graphql") \
        or path.endswith(".json")


# A download that may work on a later try: a timeout, a dropped or reset connection (not a TLS or proxy refusal,
# which fails the same way every time), 429 or 5xx. Used by datasheet.PdfStore (PDF downloads only): RETRIES more
# tries, the wait doubling from BACKOFF s, or the server's Retry-After up to RETRY_AFTER_MAX s.
RETRIES, BACKOFF, RETRY_AFTER_MAX = 2, 2.0, 30.0
TRANSIENT = re.compile(r"^(ReadTimeout|ConnectTimeout|Timeout|ConnectionError|ChunkedEncodingError|ReadTimeoutError|"
                       r"ProtocolError|IncompleteRead)\b|ConnectionResetError|Connection reset|RemoteDisconnected")


def retry_after(value):
    """A Retry-After header (seconds, or an HTTP date) -> seconds to wait, capped at RETRY_AFTER_MAX; None if unreadable."""
    v = str(value or "").strip()
    if re.fullmatch(r"\d+(\.\d+)?", v):
        return min(float(v), RETRY_AFTER_MAX)
    from datetime import datetime, timezone
    from email.utils import parsedate_to_datetime
    try:
        when = parsedate_to_datetime(v)
    except (TypeError, ValueError, IndexError):
        return None
    if when is None:
        return None
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    return min(max(0.0, (when - datetime.now(timezone.utc)).total_seconds()), RETRY_AFTER_MAX)


def redact(url):
    u = urlparse(url)
    q = [(k, "REDACTED" if SECRET_Q.search(k) else v) for k, v in parse_qsl(u.query, keep_blank_values=True)]
    return urlunparse(u._replace(query=urlencode(q))) if q else url


# Credential parameters by their whole name: left out of the cache key (a rotated key keeps its cached answers). A
# name that only ends in token/key (pageToken, nextToken, continuationToken, sortkey) is part of the request and of
# the key: page 2 is not page 1. The stored URL is still redacted with SECRET_Q.
CRED_Q = re.compile(r"(api[_-]?key|apikey|x-api-key|key|token|secret|password|passwd|signature|sig|client[_-]?secret|"
                    r"access[_-]?token|auth[_-]?token|subscription[_-]?key)", re.I)


def key_url(url):
    u = urlparse(url)
    q = [(k, "REDACTED" if CRED_Q.fullmatch(k) else v) for k, v in parse_qsl(u.query, keep_blank_values=True)]
    return urlunparse(u._replace(query=urlencode(q))) if q else url


# A part search that listed nothing is kept a day, not the whole TTL: the 1000-part run of 2026-11-17 decided some 60
# lines on Mouser / DigiKey search answers a day and a half old, so a part a catalogue adds, or an answer from a bad
# minute, is not seen for a week. A found part keeps the full TTL. An API's 404 keeps it too: DigiKey's productdetails
# says 404 for every part several makers sell, and its keyword search (which is re-asked) decides those.
NEG_TTL = 86400


def empty_answer(url, status, text):
    """True for an API's 2xx search answer that lists no part (Mouser's
    SearchResults.Parts, DigiKey's keyword Products / ExactMatches, JLCPCB's componentPageInfo.list)."""
    if not api_url(url):
        return False
    if not (200 <= status < 300) or len(text) > 65536:
        return False
    try:
        d = json.loads(text)
    except ValueError:
        return False
    if not isinstance(d, dict):
        return False
    if isinstance(d.get("SearchResults"), dict):
        return not d["SearchResults"].get("Parts")
    if "Products" in d or "ExactMatches" in d:
        return not d.get("Products") and not d.get("ExactMatches")
    page = (d.get("data") or {}).get("componentPageInfo") if isinstance(d.get("data"), dict) else None
    if isinstance(page, dict):
        return not page.get("list")
    return False


# Hosts whose API allows fewer calls than one a second: the least time between two calls to them (s). Mouser's Search
# API allows 30 a minute (and answers 403 to the 31st), so a BOM of 100 lines kept getting refused for a minute.
HOST_INTERVAL = {"api.mouser.com": 2.1}


# Hosts whose API terms say how long an answer may be kept (s): not served after that, --offline included, and deleted.
# Nexar: no use "to cache and/or store data for more than twenty-four (24) hours" (nexar.com/api/legal, 1.2(vi)).
# The age is the fetch time written in the entry: a file's own date starts again when the cache is copied.
HOST_KEEP = {"api.nexar.com": 86400}
_ENTRY_HEAD = re.compile(rb'\{"url": "https?://([^/"?]+)[^"]*"(?:, "fetched": (\d{1,12}(?:\.\d+)?)(?=,))?')
_OTHERS = {}                                  # cache folder -> its file names known to be of no HOST_KEEP host


def _in_keep(host, fetched):
    """True for an answer of a HOST_KEEP host young enough to use. No fetch time (stored by an ecadlib before it was
    written) or one that is to come (a clock set back; 5 minutes between two machines are allowed): its age is not known."""
    return isinstance(fetched, (int, float)) and -300 <= time.time() - fetched < HOST_KEEP[host]


class CachedHTTP:
    def __init__(self, cache_dir="out/http_cache", min_interval=1.0, ttl_s=7 * 86400,
                 offline=False, timeout=20):
        self.dir = Path(cache_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        from . import migrate as MG                   # a cache stamped by a newer ecadlib is refused (never misread)
        MG.open_folder(self.dir, ["http_cache"], write=False)
        self.min_interval, self.ttl, self.offline, self.timeout = min_interval, ttl_s, offline, timeout
        self._drop_kept()
        self._last = {}  # host -> last request time
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.log = []  # (method, url, status/error, cached)

    def _drop_kept(self):
        """Delete every stored answer its host's terms no longer allow (HOST_KEEP), found by the URL each entry starts
        with. Only that start is read, and of another host's entry once per process."""
        others = _OTHERS.setdefault(str(self.dir.resolve()), set())
        for f in self.dir.glob("*.json"):
            if f.name in others:
                continue
            try:
                with open(f, "rb") as fh:
                    m = _ENTRY_HEAD.match(fh.read(1024))
                host = m.group(1).decode("ascii", "replace").lower() if m else ""
                if host not in HOST_KEEP:
                    others.add(f.name)
                elif not _in_keep(host, float(m.group(2)) if m.group(2) else None):
                    f.unlink()
            except OSError:                          # another process holds or removed it: left to it
                pass

    def _key(self, method, url, body, headers=None):
        # headers that change the answer (DigiKey's X-DIGIKEY-Locale-Currency: the same URL priced in EUR or USD) are
        # part of the key; auth headers never are (tokens rotate, and must not decide what is cached)
        vary = sorted((k.lower(), str(v)) for k, v in (headers or {}).items() if VARY_H.search(k))
        extra = "".join(f"\n{k}: {v}" for k, v in vary)
        return hashlib.sha256(f"{method}\n{url}\n{body or ''}{extra}".encode()).hexdigest()[:32]

    def request(self, method, url, body=None, headers=None, cache=True, timeout=None):
        """cache=False: never read or store (credentials in the URL or body, tokens in the response). timeout: seconds
        for this request (default: the client's).
        Query-string secrets (apiKey=, token=...) are redacted from cache keys and stored URLs.
        A 2xx answer whose body is an error (error_body) is neither stored nor served from an older cache entry."""
        f = self.dir / f"{self._key(method, key_url(url), body, headers)}.json"
        kept = urlparse(url).netloc.lower()
        kept = kept if kept in HOST_KEEP else None
        d = None
        # a 404 is kept too (a part that is not there stays not there), unless it is an HTML page answering an API
        # URL: a proxy / captive portal's block page, not the API's own "not found". A raw file's host (GitLab) sends
        # its own HTML 404 page: that one is cached (R-FX13-3)
        bad = lambda st, text: (200 <= st < 300 and (error_body(text) or page_not_data(url, text))) or \
            (st == 404 and api_url(url) and page_not_data(url, text))
        try:
            age = time.time() - f.stat().st_mtime
        except OSError:                              # not stored, or just deleted by another client
            age = None
        if cache and age is not None and (self.offline or age < self.ttl):   # offline: stale beats nothing
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                d = d if isinstance(d, dict) and isinstance(d.get("status"), int) and isinstance(d.get("text"), str) else None
            except (OSError, ValueError):            # a damaged entry (crash, full disk) is a miss, not a crash
                d = None
            if d is not None and kept and not _in_keep(kept, d.get("fetched")):
                d = None                             # --offline too
                with contextlib.suppress(OSError):
                    f.unlink()
            if d is not None and bad(d["status"], d["text"]):
                d = None
            elif d is not None and not self.offline and age >= min(NEG_TTL, self.ttl) \
                    and empty_answer(url, d["status"], d["text"]):
                d = None                             # a day-old "not found": asked again (NEG_TTL)
        if d is not None:
            self.log.append((method, url, d["status"], True))
            return Response(d["status"], d["text"], from_cache=True)
        if self.offline:
            self.log.append((method, url, "offline-miss", False))
            return Response(0, "", error="offline: not in cache")
        host = urlparse(url).netloc
        wait = max(self.min_interval, HOST_INTERVAL.get(host, 0)) - (time.time() - self._last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        self._last[host] = time.time()
        try:
            from .term import waiting, source_name               # a slow source says so on the terminal
            with waiting(source_name(host)):
                r = self.s.request(method, url, data=body, headers=headers, timeout=timeout or self.timeout)
        except requests.RequestException as e:
            m = re.search(r"Tunnel connection failed: ([^'\")]+)", str(e))
            text = re.sub(r"([?&])([^=&\s'\"]+)=([^&\s'\")]*)",          # the URL in the message: no ?apiKey= value
                          lambda q: f"{q[1]}{q[2]}=REDACTED" if SECRET_Q.search(q[2]) else q[0], str(e))
            msg = f"{type(e).__name__}: " + (f"proxy CONNECT refused ({m.group(1).strip()})" if m else text[:120])
            self.log.append((method, url, msg, False))
            return Response(0, "", error=msg)
        self.log.append((method, url, r.status_code, False))
        if cache and (200 <= r.status_code < 300 or r.status_code == 404) and not bad(r.status_code, r.text):
            tmp = f.with_name(f"{f.stem}.{os.getpid()}.{threading.get_ident()}.tmp")   # own temp file per writer: two
            tmp.write_text(json.dumps({"url": redact(url), **({"fetched": round(time.time(), 1)} if kept else {}),
                                       "status": r.status_code, "text": r.text}), encoding="utf-8")
            try:
                fsutil.replace(tmp, f)               # threads fetching one URL never share one
            except PermissionError:                  # Windows: another client still has the entry open after its tries;
                with contextlib.suppress(OSError):   # the answer is returned all the same, only not kept
                    tmp.unlink()
        return Response(r.status_code, r.text, error=None if r.ok or r.status_code == 404
                        else f"HTTP {r.status_code}", headers=dict(getattr(r, "headers", None) or {}))

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, body, **kw):
        return self.request("POST", url, body=body, **kw)
