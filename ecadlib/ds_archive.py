"""The Internet Archive's saved copy of a datasheet link that gives no PDF here ([datasheet] archive, on by default).

A BOM's datasheet link often dies (the maker renumbered its documents, moved its site, was bought) or is refused to
every automatic way of downloading it (pdf_fetch). The Wayback Machine (web.archive.org) has usually saved the PDF
that link once gave. Once none of a part's links gave a PDF, datasheet.Reader.job asks the Archive's availability API
for the newest good capture of each such link and downloads it as it downloads any link; the PDF must still name the
part. Free, no key, no account.

What is sent: the link itself, to archive.org, and only a public one (asked()): never a link to this machine, a
private network's address, an intranet name, a link with a user name in it or one that holds a key or a signature.
An AI provider is given a link under the same rule (datasheet.private_link). The copy can be an older revision than
the maker's current one, so the part's review says where the PDF came from and when it was saved."""
import contextlib
import json
import re
from urllib.parse import quote, unquote, urlsplit

API = "https://archive.org/wayback/available?url="
WHERE = "Internet Archive"
MAX_LINKS = 3                                          # links asked for per part (a part rarely has more)
TRIES = 2                                              # asks per lookup while the Archive is down (a 5xx, a timeout)
PACE_S = 4.0                                           # seconds between two requests to the Archive, lookups and downloads
REST_S = 3600.0                                        # after it says "too many requests" (429): not asked again for this long
OLDER = 2                                              # older captures tried when the newest is not the PDF
STEP_DAYS = 365                                        # how far back each older capture is asked for
# names only a private network answers: never sent to the Archive (a name that does not resolve here says nothing:
# a maker's old domain no longer resolves either, and that is the link an archived copy is for)
# (nor is a link to one followed when the person did not choose it: datasheet.unsafe_download)
_INTRANET = re.compile(r"\.(local|localdomain|lan|internal|intranet|corp|home(\.arpa)?|private|test|invalid|localhost)\.?$", re.I)
# the names under which a link holds a key, a signature or a session (access_token, tokenId, X-Amz-Signature, jsessionid, pwd)
_SECRET_Q = re.compile(r"((key|token|secret|password|passwd|passcode|signature|sig|auth|authorization|bearer|credentials?)([_\-]?id)?|"
                       r"expires|policy|session_?id|sessid)$|^x-amz-|^x-goog-|"
                       r"(^|[^a-z])(sign|pwd|pass|jwt|hmac|hm|ticket|session|sdata|login|user_?name|e_?mail)$", re.I)
_SIGNED = re.compile(r"(?<!\w)eyJ[\w\-]{8,}\.[\w\-]{8,}")    # a signed token says what it is, whatever its name (JWT: '{"' in base64)
# places people and companies keep their own files in, with the addresses they download from: the link to a file is often
# the key to it (whoever has it opens the file), and often names its owner
_FILE_STORE = re.compile(
    r"(^|\.)(sharepoint\.(com|us|de|cn)|sharepoint-mil\.us|onedrive\.com|(onedrive|skydrive|storage)\.live\.com|docs\.live\.net|1drv\.(ms|com)|"
    r"livefilestore\.com|microsoftpersonalcontent\.com|(drive|docs|drive\.usercontent)\.google\.com|googleusercontent\.com|"
    r"dropbox(usercontent)?\.com|db\.tt|box\.(com|net)|boxcloud\.com|365\.altium\.com|"
    r"we\.tl|wetransfer\.com|sharefile\.(com|eu)|egnyte\.com|icloud(-content)?\.com|mega\.(nz|io|app|co\.nz)|slack(-files)?\.com|"
    r"notion\.(so|site)|atlassian\.net|workdrive\.zoho(public|external)?\.[a-z.]+|(feishu|larkoffice|larksuite)\.(cn|com)|"
    r"quickconnect\.(to|cn)|synology\.me)$", re.I)
_SNAPSHOT = re.compile(r"https?://web\.archive\.org/web/(\d{14})/(\S+)$")
# what a link's failure says of this machine's network, not of the link: the Archive would not answer either
_NO_NETWORK = re.compile(r"proxy CONNECT refused|ProxyError|offline and not downloaded", re.I)
# ... and failures an older copy of the same document would repeat, or that say the link must not be used at all
_SAME_AGAIN = re.compile(r"doesn't mention |: a guessed link, |: not downloaded \(|larger than \d+ MB|redirected to .*, not (used|followed)")


def _names(text):
    """The names of the values in a link's text, wherever they stand: 'token' of '?token=1', '/token=1/', '~token=1', 'token[0]=1'
    and 'q[token]=1'. The = that ends a coded value ('...ohw==') names nothing."""
    found, parts = [], text.split("=")
    for before, after in zip(parts, parts[1:]):
        if after[:1] not in ("", "&", ";", "#"):
            found += re.split(r"[\[\]]", re.split(r"[\s?&;#/|,~!$]", before.rstrip())[-1])
    return [re.sub(r"^[\W_]+|[\W_]+$", "", x) for x in found]


def _not_public(link):
    """Why a link's server is no public one, from its name alone, or None."""
    u = urlsplit(link)
    host = (u.hostname or "").lower()
    if u.username or u.password:
        return "the link holds a user name or password"
    if "." not in host.strip(".") or _INTRANET.search(host):
        return f"{host or 'no host'} is not a public site's name"
    if _FILE_STORE.search(host.rstrip(".")):
        return f"a link to a file at {host} can open it for whoever has the link"
    return None


def _inside(text):
    """Why a link that stands in another link's text is private, or None: '?url=https://nas.local/ds.pdf', the same in the
    path or behind the #, and with its scheme left out ('/viewer/10.0.0.5/ds.pdf')."""
    import ipaddress
    from .datasheet import unsafe_download
    text = text.replace("\\", "/")
    for scheme, host in re.findall(r"(https?|ftp|file):/+([^/\s?#]*)", text, re.I):
        why = _not_public(f"{scheme}://{host}") or unsafe_download(f"{scheme}://{host}", public=True, resolve=False)
        if why:
            return why
    for word in re.split(r"[^\w.\-]+", text):
        if _FILE_STORE.search(word) or _INTRANET.search(word):
            return _not_public(f"http://{word}")
        if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", word):
            with contextlib.suppress(ValueError):
                if ipaddress.ip_address(word).is_private:
                    return f"{word} is a private network's address"
    return None


def asked(url, resolve=True):
    """Why a link is never sent to the Archive, or None when it may be: a public http(s) link with nothing private
    in it (datasheet.unsafe_download's rule for a web search's link, plus intranet names, user names, keys and
    signatures, private file stores; also for a link inside the link: a viewer's ?file=https://...). resolve=False:
    from the link's text alone, no name lookup. The reason never repeats a key."""
    from .datasheet import unsafe_download
    try:
        why = _not_public(str(url))
        if why:
            return why
        text = re.sub(r"^[^/?#]*//[^/?#]*", "", str(url))
        for _ in range(6):                                # as written, then without its %-codes (a link inside is coded twice)
            if _SIGNED.search(text) or any(_SECRET_Q.search(n) for n in _names(text)):
                return "the link holds a key or a signature"
            why = _inside(text)
            if why:
                return f"it holds another link: {why}"
            text, coded = unquote(text), text
            if text == coded:
                return unsafe_download(url, public=True, resolve=resolve)
    except ValueError:
        return "not a valid URL"
    return "the link is coded too often to be read"


def worth(error):
    """Could an archived copy help after this failure of the link itself? Not when this machine's network refused
    (the Archive is as far away), nor when the same document would fail the same way (it does not name the part, it
    is too large) or the link must not be downloaded at all."""
    e = re.sub(r" \(also tried .*\)$", "", str(error or ""), flags=re.S)
    return bool(e) and not _NO_NETWORK.search(e) and not _SAME_AGAIN.search(e)


def query(url, before=None):
    """The availability API's URL for a link (the link whole, percent-encoded: its own query and %20 kept).
    before: "YYYYMMDD", the capture closest to that day instead of the newest."""
    return API + quote(str(url), safe="") + (f"&timestamp={before}" if before else "")


def earlier(saved, days=STEP_DAYS):
    """The day `days` before a capture's day ("YYYY-MM-DD") as the API's timestamp "YYYYMMDD"."""
    import datetime
    return (datetime.date.fromisoformat(saved) - datetime.timedelta(days=days)).strftime("%Y%m%d")


def parse(text):
    """The API's answer -> (the capture's raw-bytes URL, the day it was saved "YYYY-MM-DD"), or None: no capture, one
    that was not a 200, or an answer that is not the API's. The raw URL (the capture's timestamp + "id_") gives the
    file as the site sent it, with none of the Wayback Machine's page around it."""
    try:
        snap = json.loads(text)["archived_snapshots"]["closest"]
        ok = snap.get("available") is True and str(snap.get("status")) == "200"
        m = _SNAPSHOT.match(str(snap.get("url") or "").strip())
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
    if not ok or not m:
        return None
    ts = m.group(1)
    return f"https://web.archive.org/web/{ts}id_/{m.group(2)}", f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}"


# The Archive is a free public service, and it blocks a network it takes for an abusive bot (test of 2026-11-13: after
# 40 parts in 25 minutes, about 60 requests paced only at a second apart with 429s tried again at once, the PC got
# "Your request is being blocked because our system has flagged it"). So every request to it, from every reader in the
# process, waits PACE_S after the last one, and a 429 from either of its hosts ends its use for REST_S: no retry.
_STATE = {"last": 0.0, "rest_until": 0.0}
_LOCK = __import__("threading").Lock()
LIMITED = "the Internet Archive is limiting requests from this network (HTTP 429); it is not asked again in this run"


def resting(clock=None):
    """Did the Archive say "too many requests" less than REST_S ago (in this process)?"""
    import time
    return (clock or time.monotonic)() < _STATE["rest_until"]


def rest(clock=None):
    import time
    _STATE["rest_until"] = (clock or time.monotonic)() + REST_S


def pace(sleep=None, clock=None):
    """Wait until PACE_S has passed since the last request to the Archive (one at a time, process-wide)."""
    import time
    clock = clock or time.monotonic
    with _LOCK:
        wait = PACE_S - (clock() - _STATE["last"]) if _STATE["last"] else 0
        if wait > 0:
            (sleep or time.sleep)(wait)
        _STATE["last"] = clock()


def limited(error):
    """Is this failure of an Archive download its "too many requests" answer?"""
    return bool(re.search(r"HTTP 429\b", str(error or "")))


def _ask(q, http, timeout):
    if http is not None and hasattr(http, "get"):
        r = http.get(q)
        return getattr(r, "status", 0), getattr(r, "text", "") or "", getattr(r, "error", None)
    import requests
    try:
        r = requests.get(q, timeout=timeout, headers={"Accept": "application/json"})
        return r.status_code, r.text, None
    except requests.RequestException as e:
        return 0, "", f"{type(e).__name__}: {str(e)[:120]}"


def lookup(url, http=None, timeout=20, before=None, sleep=None, tries=TRIES):
    """Ask the Archive for its newest good capture of url (before: the one closest to that day, "YYYYMMDD") ->
    ((raw URL, day), None) or (None, why). http: an httpcache.CachedHTTP (its cache and offline switch), else one
    plain request. Each ask is paced (pace). A 429 ends the Archive's use for REST_S (LIMITED) and is never asked
    again; an Archive that is down (a 5xx, a timeout, a dropped connection) is asked once more, 5 s later; a proxy
    refusal or being offline is not (asking again changes nothing)."""
    import time
    if resting():
        return None, LIMITED
    q, why = query(url, before), ""
    for n in range(tries):
        pace(sleep)
        status, text, err = _ask(q, http, timeout)
        if not err and 200 <= (status or 0) < 300:
            got = parse(text)
            return (got, None) if got else (None, "the Internet Archive has no saved copy of it")
        if status == 429:
            rest()
            return None, LIMITED
        why = f"the Internet Archive did not answer ({err if err and not status else f'HTTP {status}'})"
        down = 500 <= (status or 0) < 600 or (not status and not _NO_NETWORK.search(err or "")
                                               and "offline" not in (err or ""))
        if not down or n + 1 == tries:
            break
        (sleep or time.sleep)(5)
    return None, why + (f" ({n + 1} tries)" if n else "")


# a capture that is not the file the link once gave (a bot-check or "moved" page the Archive saved as a 200, a cut-off
# save): an older capture can be the PDF. One that is the PDF of another part, or too large, is the same document
_NOT_THE_FILE = re.compile(r"not a PDF|the PDF is cut off|HTTP (?!429)[45]\d\d|the PDF opens as ")


def older_worth(error):
    """After a capture failed this way, is an older capture of the link worth asking for?"""
    return bool(_NOT_THE_FILE.search(str(error or ""))) and not _SAME_AGAIN.search(str(error or ""))


def review_line(prov):
    """The review line for a datasheet read from an archived copy (prov["archived"]: {"of", "saved"}), or None."""
    a = (prov or {}).get("archived")
    if not isinstance(a, dict):
        return None
    return (f"datasheet from the Internet Archive's copy of {a.get('of')} saved {a.get('saved')} (the link gave no PDF "
            "here): the maker may have a newer revision; check the package drawing against the current datasheet")
