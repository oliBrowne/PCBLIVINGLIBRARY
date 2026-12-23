"""Web UI: drag in a BOM, review the triage, generate and approve footprints, export to Altium.

    ecadlib ui --lib path/to/kicad/libs [--workspace ecadlib_workspace] [--port 8765] [--offline]
    (or: python -m ecadlib.ui ...)

Standard library only (http.server), bound to 127.0.0.1; a single-user desktop tool, provider API keys stay in
ecadlib's own key store (or the user's environment); the server never returns one. Every request needs this run's
key (ecadlib.ui.access): the browser gets it from the link the launcher opens, other programs have none."""
import argparse, contextlib, ipaddress, itertools, json, mimetypes, re, secrets, socket, sys, threading, os, time, \
    traceback, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ..localserver import NoLookupBind
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, unquote_plus, urlparse

from ..app import WAITING, LibraryBusy, Workspace
from .. import easy_setup as ES
from . import access as AC

STATIC = Path(__file__).with_name("static")


def _save_bug(where, e):
    """An error ecadlib did not expect: saved on this computer for `ecadlib report-bug` / Report a bug."""
    from .. import bugreport
    from ..cliutil import friendly
    if friendly(e) is None:                    # a wrong path or a missing package is not a bug
        bugreport.record(where, e)
MAX_UPLOAD = 20 * 1024 * 1024
MAX_JSON = 2 * 1024 * 1024                 # JSON bodies: no 20 MB parse
EXPECTED = (ValueError, KeyError, FileExistsError, json.JSONDecodeError, PermissionError)   # user errors: no traceback
LOCAL_HEADERS = {"X-Frame-Options": "DENY", "Content-Security-Policy": "frame-ancestors 'none'",
                 "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
# A file of the workspace, downloaded: whatever it holds, a browser shown it runs nothing in it.
FILE_CSP = "sandbox; default-src 'none'; frame-ancestors 'none'"
PAGES = {"/": "index.html", "/index.html": "index.html", "/setup": "setup.html"}
_QUERY_PAIR = re.compile(r"([?&])([^=&\s\"'#]*)=([^&\s\"'#]*)")


def redact_log(line):
    """A request log line with the value of every `key` in a query blanked. The name is read the way the server
    reads it (parse_qs decodes it), so `?%6Bey=<ticket>` is blanked too (review 2026-11-25 F6)."""
    def one(m):
        return m.group(0) if unquote_plus(m.group(2)).strip().lower() != "key" else f"{m.group(1)}{m.group(2)}=..."
    return _QUERY_PAIR.sub(one, line)
# Shown instead of a page to a browser that has no key of this run (review 2026-11-23, 2.1). No script, no values.
NO_KEY_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>ecadlib</title>
<meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="font: 16px/1.5 system-ui, sans-serif; max-width: 40em; margin: 4em auto; padding: 0 1em">
<h1 style="font-size: 20px">Open this page from ecadlib</h1>
<p>__WHY__</p>
<p>To open it: press <b>Open ecadlib</b> in the small ecadlib window, use the ecadlib menu in Altium or KiCad, or run
<code>ecadlib start</code> again. Each of them opens this page with the key of the ecadlib that is running.
Started with <code>ecadlib ui --no-browser</code> in a terminal (for example on another computer, over SSH)? It
printed the link to open.</p>
<p style="color: #555">Why: the page can change your stored keys and start paid reads, so it answers only to the
browser that ecadlib opened, not to any program on this computer.</p></body></html>"""
NO_KEY = "this page has no key of the ecadlib that is running (it was started again, or the page was not opened by " \
         "ecadlib): open it again from the ecadlib window, the Altium / KiCad menu, or with `ecadlib start`"
# Actions that rewrite library files under change control: while another run holds the library lock they are queued
# as a job that waits for it (Handler._or_queue). Decisions (sign-off, release anyway) are recorded at once instead.
QUEUED = {"/api/resolve/choose", "/api/change/decide", "/api/change/revert", "/api/dedupe"}


class Cancelled(Exception):
    """Raised inside a job's progress callback once someone pressed Stop (checked between lines / parts)."""


class Jobs:
    """Long actions (triage looks parts up online, about a second per request) run in a thread; the page polls.
    A job has an optional key: a second job with the same key, e.g. the librarian on one BOM, is refused while the
    first runs. A job keeps a short list of
    per-part lines ({key, n, total, name, state, text}) for the live progress list, and can be stopped (cancel)."""
    MAX_LINES = 400

    def __init__(self, root=None):
        self.jobs, self.ids, self.lock = {}, itertools.count(1), threading.Lock()
        self.root = root
        self.threads = []

    def start(self, fn, *args, label="", key=None, tool=None):
        with self.lock:
            if key and self.running(key):
                raise FileExistsError(f"already running for {key.split(':', 1)[-1]}; wait for it to finish")
            jid = f"{next(self.ids)}-{secrets.token_hex(6)}"
            job = {"id": jid, "state": "running", "done": 0, "total": 0, "label": label, "result": None, "error": None,
                   "key": key, "lines": [], "cancel": False, "started": time.time(), "tool": tool}
            self.jobs[jid] = job
            for old in [k for k in self.jobs if self.jobs[k]["state"] != "running"][:-20]:   # keep the last 20 finished
                del self.jobs[old]

        def progress(done, total, lab):
            if job["cancel"]:
                raise Cancelled()
            job.update(done=done, total=total, label=lab)

        def line(key, **kw):
            """Add or update one line of the live list (by key, e.g. the part name)."""
            with self.lock:
                cur = next((x for x in job["lines"] if x["key"] == key), None)
                if cur is None:
                    if len(job["lines"]) >= self.MAX_LINES:
                        return
                    cur = {"key": key, "n": None, "total": None, "name": key, "state": "working", "text": ""}
                    job["lines"].append(cur)
                cur.update({k: v for k, v in kw.items() if v is not None})
        progress.line = line
        progress.sort = lambda: job["lines"].sort(key=lambda x: (x["n"] is not None, x["n"] or 0))
        progress.cancelled = lambda: job["cancel"]

        def run():
            try:
                job["result"] = fn(*args, progress=progress)
                job["state"] = "done"
            except Cancelled:
                job["state"] = "cancelled"
            except Exception as e:
                if not isinstance(e, EXPECTED):
                    traceback.print_exc()
                    _save_bug(f"web UI job: {tool or (key or 'job').split(':', 1)[0]}", e)
                job["error"], job["state"] = _msg(e, self.root), "error"
            job["seconds"] = round(time.time() - job["started"], 1)
        th = threading.Thread(target=run, daemon=True)
        self.threads = [t for t in self.threads if t.is_alive()] + [th]
        th.start()
        return {"job": jid}

    def wait(self, timeout=30):
        """Wait for the running jobs' threads (tests, before their workspace folder is removed)."""
        end = time.time() + timeout
        for th in list(self.threads):
            th.join(max(0, end - time.time()))

    def running(self, key):
        return next((j for j in list(self.jobs.values()) if j["key"] == key and j["state"] == "running"), None)

    def get(self, jid):
        job = self.jobs.get(jid)
        if not job:
            return None
        out = {k: v for k, v in job.items() if k not in ("key", "lines")}
        out["lines"] = [dict(x) for x in list(job["lines"])]
        out["elapsed"] = job.get("seconds") or round(time.time() - job["started"], 1)
        return out

    def cancel(self, jid):
        """Ask a running job to stop at its next line or part. -> the job, or None when unknown."""
        if self.get(jid) is None:
            return None
        job = self.jobs[jid]
        if job["state"] == "running":
            job["cancel"] = True
        return self.get(jid)


def _triage_word(status):
    s = str(status or "")
    return ("in your library" if s.startswith("in_library") else "not fitted" if s.startswith("dnp")
            else "unverified" if s.startswith("unverified") else "needs work")


def _line_lines(progress, what=None):
    """Triage progress -> one live line per BOM line ("3/14 CL05B104KO5NNNC  checking")."""
    def cb(done, total, label):
        progress(done, total, label)
        if what:
            progress.line("__triage", state="working", text=f"{what}: line {min(done + 1, total)} of {total}")
        elif done < total:
            progress.line(f"line {done + 1}", n=done + 1, total=total, name=label, state="working",
                          text=f"{done + 1}/{total} {label}  checking")
    cb.line = progress.line
    return cb


_PART = re.compile(r"^\[(\d+)/(\d+)\] (.+)$")
_DONE = re.compile(r"^(done|open|skip) +(\S.*?) +sym=(\S+) +fp=(\S+)")


def _part_lines(progress):
    """The librarian's log lines -> real part counts and one live line per part ("3/14 SOT-23  ready")."""
    state = {"total": 0, "n": 0, "prev": None}

    def cb(done, total, label):
        m, d = _PART.match(label or ""), _DONE.match(label or "")
        if m:
            n, tot, name = int(m.group(1)), int(m.group(2)), m.group(3).strip()
            if state["prev"]:
                pn, pname = state["prev"]
                progress.line(pname, state="found", text=f"{pn}/{tot} {pname}  looked up")
            state.update(total=tot, n=n, prev=(n, name))
            progress(n - 1, tot, name)
            progress.line(name, n=n, total=tot, name=name, state="working", text=f"{n}/{tot} {name}  looking up")
        elif d:
            word = {"done": "found", "open": "still missing a symbol or footprint", "skip": "already done"}[d.group(1)]
            progress.line(d.group(2), name=d.group(2), state="found" if d.group(1) != "open" else "missing",
                          text=f"{d.group(2)}  {word}")
            if state["total"]:
                progress(state["total"], state["total"], "release check")
        elif not state["total"]:                            # the log's own wording stays in the log
            progress(0, 0, "finding symbols and footprints" if (label or "").startswith("finding") else "checking the BOM lines")
        else:
            progress(state["n"], state["total"], "checking each part before release")
    cb.line = progress.line
    return cb


def _final_lines(progress, r):
    """After the release check: every part's line says ready / held / waiting for sign-off."""
    from .. import messages as M
    rows = (r.get("review") if isinstance(r, dict) else None) or []
    n = len(rows)
    for i, x in enumerate(rows, 1):
        word = M.status_word(x["status"])
        progress.line(x["part"], n=i, total=n, name=x["part"], state=x["status"], text=f"{i}/{n} {x['part']}  {word}")
    progress.sort()
    return r


def _usd(v):
    """An approved amount from the page: a number of dollars, or None (not approved / no price known)."""
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v < 1e6:
        raise ValueError("approved_usd must be a number of dollars")
    return float(v)


def _msg(e, root=None):
    m = (e.args[0] if isinstance(e, KeyError) and e.args else str(e)) or type(e).__name__
    if root:                                                # workspace paths as the person sees them: relative
        m = str(m).replace(str(root) + os.sep, "").replace(str(root) + "/", "").replace(str(root), "the workspace")
    from .. import messages as M                            # absolute paths and module names never reach the page
    m = M.clean(m)
    return (m if isinstance(e, (ValueError, FileExistsError, PermissionError, KeyError))
            else f"Something went wrong ({type(e).__name__}: {m}). The terminal running ecadlib ui shows the details.")[:600]


def _names(v):
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise ValueError("allow / unallow must be a list of part names")
    return v


def _str(v, what, optional=False):
    """A string field from a JSON body. No identity is ever filled in here: an approval names its user explicitly."""
    if v is None and optional:
        return None
    if not isinstance(v, str) or (not optional and not v.strip()):
        raise ValueError(f"{what} must be a non-empty string")
    return v


_LOCAL_WHO = []


def local_who(root=None):
    """This computer's user, as approvals records it (ECADLIB_USER, git config, login name); looked up once. root: the
    workspace, whose project can have a git name of its own (the page itself runs in any folder)."""
    if not _LOCAL_WHO:
        from ..approvals import identity
        _LOCAL_WHO.append(identity(cwd=root))
    return _LOCAL_WHO[0]


def _no_constant(c):
    """json.loads takes NaN / Infinity, which JSON itself does not: refused (a 400), never handed to int() / float()."""
    raise ValueError(f"{c} is not a number JSON allows")


def _list_of_str(v, what):
    """None, or a list of names (librarian sources, parts to look up again) from a JSON body."""
    if v is None:
        return None
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
        raise ValueError(f"{what} must be a list of names")
    return v


def _strs(v, what):
    """A list of path strings from a JSON body (scan sources: any folder the person types, read for names only)."""
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, str) and len(x) < 1000 and "\0" not in x for x in v):
        raise ValueError(f"{what} must be a list of paths")
    return [x for x in v if x.strip()]


def page_bytes(name, nonce):
    """A page of the UI with this response's nonce on its own <script> tags: the Content-Security-Policy sent with it
    (page_csp) lets only those run, so markup that reaches the page from a file (a part name, a report) cannot run
    script, whatever the page's escaping missed (review 2026-11-23, 2.7)."""
    return (STATIC / name).read_text(encoding="utf-8").replace("<script", f'<script nonce="{nonce}"').encode("utf-8")


def page_csp(nonce):
    """Only this response's own <script> tags run (not 'self': /api/file serves workspace files from this address,
    and a file someone sent must not be loadable as the page's script; second review 2026-11-23, M1)."""
    return {"Content-Security-Policy": f"frame-ancestors 'none'; script-src 'nonce-{nonce}'; object-src 'none'; "
                                       "base-uri 'none'; form-action 'self'"}


def enter_page(session, to, nonce):
    """The answer to a launcher's link: a page that keeps the session key in this tab (sessionStorage is per address
    and port, and the browser never sends it anywhere by itself) and goes on to the address without the key."""
    val = lambda v: json.dumps(v).replace("<", "\\u003c")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>ecadlib</title></head><body>'
            f'<script nonce="{nonce}">try {{ sessionStorage.setItem({val(AC.STORE)}, {val(session)}); }} catch (e) {{}}\n'
            f'location.replace({val(to)} + location.hash);</script>'
            '<noscript>ecadlib\'s page needs JavaScript.</noscript></body></html>').encode("utf-8")


HOW_TO_ANSWER = ("This page was opened by a program (a second `ecadlib start`, or the Altium / KiCad menu), so it "
                 "cannot take your answer. Answer on the page ecadlib opened itself: press Open ecadlib in the small "
                 "ecadlib window. If ecadlib has no window (the menu started it), stop it and run `ecadlib start`.")


def confirm_list(root, can_answer=True):
    """The requests waiting for the person (ecadlib.confirm) as the page shows them: what each asks, in plain lines,
    what "yes" does, built from the request's own fields, and `shown`, the hash of exactly that, which the page
    sends back with the answer (review 2026-12-06, S1). can_answer: whether this session may answer (a browser
    session of a link ecadlib opened itself); when not, `how` says the one way that works, and the page shows that
    in place of a Yes button that would be refused (S4)."""
    from .. import confirm as CF
    from ..approvals import identity
    who = identity(None, cwd=root)
    waiting = []
    for r, lines, asks in CF.readable(root, who):          # (one that cannot be shown is left out: review 2026-12-06, C7)
        try:
            waiting.append({"id": r["id"], "kind": r["kind"], "asked_at": r.get("asked_at"), "lines": lines,
                            "asks": asks, "shown": CF.shown(r, who, root), "reason": r["kind"] == "release_anyway"})
        except Exception:
            continue
    out = {"who": CF.plain(who), "can_answer": bool(can_answer), "waiting": waiting}
    if not can_answer:
        out["how"] = HOW_TO_ANSWER
    return out


def confirm_answer(root, b, ws=None):
    """The person's yes or no to one request (decision 2026-12-01, review 2026-11-25 X1: on the page, not at a
    terminal an assistant can hold). A yes carries `shown`, the hash /api/confirm gave for the request as the page
    showed it: refused when the request is another by now. -> what was done."""
    from .. import confirm as CF
    from ..approvals import identity
    rid, answer = _str(b.get("id"), "id"), b.get("answer")
    if answer not in ("yes", "no"):
        raise ValueError("answer is yes or no")
    if answer == "no":
        return CF.refuse(root, rid)
    seen = _str(b.get("shown"), "shown", True)
    if not seen:
        raise ValueError("not carried out: the answer does not say which request text it is for (reload the page)")
    try:
        return CF.grant(root, rid, identity(None, cwd=root), _str(b.get("reason"), "reason", True) or "",
                        log=lambda *a: None, seen=seen, ws=ws)
    except SystemExit as e:                                # a command line's exit inside the answer: still an answer
        raise ValueError(f"not carried out: {e.code if isinstance(e.code, str) else 'the command refused it'}") from None


def make_handler(ws: Workspace, access=None):
    access = access or AC.Access()                         # this run's key (the desktop app passes its own)
    jobs = Jobs(ws.root)
    write_lock = threading.Lock()                          # one writer at a time in the workspace

    class H(BaseHTTPRequestHandler):
        server_version = "ecadlib-ui/0.1"
        job_runner = jobs
        _body_read = False
        access_ = access

        def log_message(self, fmt, *args):                 # (the key of a link never reaches the log)
            sys.stderr.write("ui: " + redact_log(fmt % args) + "\n")

        def _send(self, code, body, ctype="application/json", headers=None):
            data = body if isinstance(body, bytes) else (json.dumps(body) if ctype == "application/json" else body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for k, v in LOCAL_HEADERS.items():             # no other page may frame the UI (clickjacking)
                if k not in (headers or {}):                # (a page brings its own, stricter policy)
                    self.send_header(k, v)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _host_ok(self):
            """Refuse DNS-rebinding requests: the Host header must name this server's own loopback address."""
            port = self.server.server_address[1]
            names = {"127.0.0.1", "localhost", "[::1]", self.server.server_address[0]}
            ok = {f"{h}:{port}" for h in names} | (names if port == 80 else set())   # browsers leave out :80
            return self.headers.get("Host") in ok

        def _origin_ok(self):
            """Stop other sites driving the API: an Origin, when sent, must be this server."""
            return self.headers.get("Origin") in (None, f"http://{self.headers.get('Host')}")

        def _gate(self, method):
            """Checks before any route runs. Returns the parsed URL, or None after sending a refusal."""
            u = urlparse(self.path)
            if not self._host_ok():
                return self._send(403, {"error": "unexpected Host header"})
            if method == "POST" and not self._origin_ok():
                return self._send(403, {"error": "cross-origin request refused"})
            if not self._key_ok(method, u):                 # (it answered: the link's page, or a refusal)
                return None
            if u.path.startswith("/api/") and not (ws.root / "uploads").is_dir():   # the workspace folder was deleted or
                with contextlib.suppress(OSError):                                   # moved while this runs: make it again
                    ws.ensure_folders()
            return u

        def _key(self):
            """The key this request carries (the page's script and this user's own programs add it), or None."""
            return self.headers.get(AC.HEADER)

        def _key_ok(self, method, u):
            """Only the browser the launcher opened (and this user's own programs) get an answer: review 2026-11-23,
            2.1. A page address with ?key=... (the launcher's link) is answered once, with a page that keeps a session
            key in that tab and goes on to the address without the key (so the key is in no history entry and no
            reload). The pages themselves hold nothing (they are ecadlib's own files); everything they show comes from
            /api, which answers only to a request that carries a key. True: go on with the request."""
            if AC.other_account(self.client_address, self.server.server_address):
                self._send(403, {"error": "this ecadlib belongs to another account on this computer"})
                return False
            q = parse_qs(u.query, keep_blank_values=True)
            if method == "GET" and "key" in q and u.path in PAGES:
                session = access.enter(q["key"][0])
                if session is None:
                    self._send(401, NO_KEY_PAGE.replace("__WHY__", "This link was used already, or is too old: each "
                                                        "link ecadlib opens works once."), "text/html; charset=utf-8")
                    return False
                rest = "&".join(f"{quote(k)}={quote(v)}" for k, vs in q.items() if k != "key" for v in vs)
                nonce = secrets.token_urlsafe(16)
                self._send(200, enter_page(session, u.path + ("?" + rest if rest else ""), nonce),
                           "text/html; charset=utf-8", page_csp(nonce))
                return False
            if (method == "GET" and (u.path in PAGES or u.path == "/hairline.js")) or access.allowed(self._key()):
                return True
            ask = self.headers.get(AC.ASK)                 # this user's own program: is it this ecadlib that answers?
            self._send(401, {"error": NO_KEY}, headers={AC.PROOF: AC.proof(access.key, ask)} if ask else None)
            return False

        def _inside(self, path):
            """ws.inside, and never ecadlib's own settings folder (the key file) when the workspace is above it."""
            p = ws.inside(path)
            if AC.private_file(p, ws.root):
                raise PermissionError("that is ecadlib's own settings folder: the page does not open files in it")
            return p

        # ---------------------------------------------------------- request bodies
        def _bom(self, body=None, write=False):
            """Web clients may only name BOMs inside the workspace (absolute paths would read any file on disk)."""
            bom = (body if body is not None else self._json()).get("bom")
            if not isinstance(bom, str) or not bom:
                raise ValueError("no BOM given")
            if len(bom) > 1000 or any(len(x) > 200 for x in bom.replace("\\", "/").split("/")):
                raise ValueError("that BOM name is too long; pick a BOM from the list")
            self._inside(bom)                              # refuses a path outside the workspace
            if write and jobs.running(self._plan_key(bom)):
                raise FileExistsError(f"the librarian is still running on {bom}; try again when it has finished")
            return bom

        @staticmethod
        def _plan_key(bom):
            """One librarian job per plan: two uploads of BOM.csv share one plan folder (Workspace._key)."""
            try:
                return "librarian:" + ws._key(ws._bom_path(bom))
            except (ValueError, OSError):
                return "librarian:" + bom

        def _body(self, limit=MAX_UPLOAD):
            self._body_read = True
            n = int(self.headers.get("Content-Length") or 0)
            if n < 0 or n > limit:
                self.close_connection = True
                if 0 < n <= MAX_UPLOAD:                     # read and drop it (in chunks, never kept), so the client
                    try:                                    # gets the 400 instead of a reset while still sending
                        while n > 0:
                            got = self.rfile.read(min(n, 65536))
                            if not got:
                                break
                            n -= len(got)
                    except (OSError, ValueError):
                        pass
                raise ValueError("bad or too large Content-Length")
            try:
                data = self.rfile.read(n)
            except TimeoutError:
                self.close_connection = True
                raise ValueError("the request took too long to arrive") from None
            if len(data) < n:
                raise ValueError("the request body was cut short")
            return data

        def _json(self):
            try:
                b = json.loads(self._body(MAX_JSON) or b"{}", parse_constant=_no_constant)
            except RecursionError:
                raise ValueError("the JSON body is nested too deeply") from None
            if not isinstance(b, dict):
                raise ValueError("expected a JSON object")
            return b

        # ---------------------------------------------------------- routes
        def do_GET(self):
            u = self._gate("GET")
            if u is None:
                return
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path in PAGES:                            # the main page; /setup: ecadlib.easy_setup
                    nonce = secrets.token_urlsafe(16)
                    return self._send(200, page_bytes(PAGES[u.path], nonce), "text/html; charset=utf-8", page_csp(nonce))
                if u.path in ES.GET_ROUTES:
                    return self._send(200, ES.GET_ROUTES[u.path](ws.root, q))
                if u.path == "/hairline.js":                    # the line figures (scripts/build_ui_figures.sh)
                    return self._send(200, (STATIC / "hairline.js").read_bytes(), "text/javascript; charset=utf-8")
                if u.path == "/api/info":
                    return self._send(200, ws.info())
                if u.path == "/api/specs":
                    return self._send(200, ws.example_specs())
                if u.path == "/api/rules":
                    return self._send(200, ws.rules_info())
                if u.path == "/api/style":
                    return self._send(200, ws.house_style())
                if u.path == "/api/status":
                    return self._send(200, ws.status())
                if u.path == "/api/bugreport":                  # the last saved error as a GitHub issue link:
                    from .. import bugreport                    # the page shows it; nothing is sent from here
                    return self._send(200, bugreport.report_for())
                if u.path == "/api/doctor":
                    return self._send(200, ws.doctor())
                if u.path == "/api/confirm":                    # what your assistant asked for over MCP (ecadlib.confirm)
                    return self._send(200, confirm_list(ws.root, access.session(self._key())))
                if u.path == "/api/triage/history":            # every finished triage, whoever ran it
                    return self._send(200, ws.triage_history())
                if u.path == "/api/triage/result":
                    try:
                        return self._send(200, ws.triage_result(q.get("id", "")))
                    except KeyError as e:
                        return self._send(404, {"error": _msg(e)})
                if u.path == "/api/parts":                      # part cards of a BOM's library plan
                    bom = self._bom({"bom": q.get("bom")})
                    if q.get("ifplan") == "1" and not ws.has_plan(bom):   # no plan yet is no error (a new BOM)
                        return self._send(200, {"plan": None})
                    return self._send(200, ws.library_parts(bom, q.get("pictures") != "0"))
                if u.path == "/api/job":                        # a running job (its live log)
                    job = jobs.get(q.get("id", ""))
                    return self._send(200, job) if job else self._send(404, {"error": "no such job"})
                if u.path == "/api/file":                       # download anything inside the workspace
                    p = self._inside(q.get("path", ""))
                    if not p.is_file():
                        return self._send(404, {"error": "not found"})
                    ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                    plain = re.sub(r'[^\x20-\x7e]|["\\]', "_", p.name)   # headers are latin-1: UTF-8 name in filename*
                    return self._send(200, p.read_bytes(), ctype,
                                      {"Content-Security-Policy": FILE_CSP,
                                       "Content-Disposition": f'attachment; filename="{plain}"'
                                                              + (f"; filename*=UTF-8''{quote(p.name, errors='replace')}" if plain != p.name else "")})
                return self._send(404, {"error": "not found"})
            except Exception as e:
                return self._error(e)

        def do_POST(self):
            self._body_read = False
            try:
                u = self._gate("POST")
                if u is None:
                    return
                try:
                    return self._post(u)
                except Exception as e:
                    return self._error(e)
            finally:
                self._drain()

        def _drain(self):
            """Read and drop a small POST body nobody read (a refused request): Windows resets a connection closed
            with unread data, and the client loses the answer it was already sent."""
            if self._body_read:
                return
            self._body_read = True
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if 0 < n <= 65536:
                    self.rfile.read(n)
                elif n:
                    self.close_connection = True
            except (OSError, ValueError):
                self.close_connection = True

        def _post(self, u):
            if u.path in ES.PERSON_ROUTES:              # setup page: writes the person's own assistant settings, so
                b = self._json()                        # only their press on a page ecadlib opened, never the run's key
                if not access.session(self._key()):
                    return self._send(403, {"error": "press this on the setup page ecadlib opened itself: press Setup "
                                                     "in the small ecadlib window, or run `ecadlib start --setup`"})
                with write_lock:
                    try:
                        return self._send(200, ES.PERSON_ROUTES[u.path](ws.root, b))
                    except (ValueError, PermissionError, OSError) as e:
                        return self._send(400, {"error": (str(e) or type(e).__name__)[:800]})
            if u.path in ES.POST_ROUTES:                # setup page (ecadlib.easy_setup)
                b = self._json()
                with write_lock if u.path in ES.WRITES else contextlib.nullcontext():
                    page_libs = lambda: [str(Path(x).resolve()) for x in ES.ws_libs(ws.root)]
                    before = page_libs() if u.path == "/api/setup" else None
                    try:
                        out = ES.POST_ROUTES[u.path](ws.root, b)
                    except (ValueError, PermissionError) as e:   # about folders the person typed on this page:
                        code = 403 if isinstance(e, PermissionError) else 400   # their full paths, not file names
                        return self._send(code, {"error": (str(e) or type(e).__name__)[:600]})
                    if before is not None and out.get("saved") and not out.get("restart"):
                        after = page_libs()             # saved here: this server uses the page's folders at once
                        ws.libs = [x for x in ws.libs if x not in before or x in after] + [
                            x for x in after if x not in ws.libs]
                    return self._send(200, out)
            if u.path == "/api/access/ticket":                    # this user's own program (a second start, the
                self._json()                                      # Altium / KiCad menu) asks for a link to open
                if not access.owner(self._key()):                 # (with the run's key, not a page's session)
                    return self._send(403, {"error": "only ecadlib itself can ask for a link to this page"})
                return self._send(200, {"ticket": access.ticket(program=True)})
            if u.path == "/api/confirm/answer":                   # the person's own answer, on this page only:
                b = self._json()                                  # a session (never the run's key, which this user's
                if not access.session(self._key()):               # programs and their assistant can read)
                    return self._send(403, {"error": HOW_TO_ANSWER})
                with write_lock:
                    return self._send(200, confirm_answer(ws.root, b, ws))
            if u.path == "/api/setup/mcp-cap":                    # what an assistant may spend unasked: the person's
                b = self._json()                                  # own setting, from a page only (as above)
                if not access.session(self._key()):
                    return self._send(403, {"error": "set this on the setup page ecadlib opened itself: press Setup in "
                                                     "the small ecadlib window, or run `ecadlib start --setup`"})
                from .. import confirm as CF
                return self._send(200, CF.set_own_cap(b.get("usd")))
            if u.path == "/api/footprint/preview":                # read-only, no lock
                b = self._json()
                return self._send(200, ws.preview_footprint(b["spec"], b.get("density")))
            if u.path == "/api/job/cancel":                       # Stop: the job ends at its next line or part
                job = jobs.cancel(_str(self._json().get("id"), "id"))
                return self._send(200, job) if job else self._send(404, {"error": "no such job"})
            if u.path == "/api/demo":                             # first visit: the bundled sample BOM, offline
                self._json()
                with write_lock:
                    rel = ws.demo_bom()
                return self._send(200, dict(jobs.start(self._demo, rel, label=rel, key=self._plan_key(rel)), bom=rel))
            if u.path == "/api/upload":
                name = unquote(self.headers.get("X-Filename", "bom.csv"))
                with write_lock:
                    rel = ws.save_upload(name, self._body())
                return self._send(200, jobs.start(self._triage, rel, label=rel))
            if u.path == "/api/triage":
                bom = self._bom()
                return self._send(200, jobs.start(self._triage, bom, label=bom))
            if u.path == "/api/librarian/run":                    # long, network-bound: a background job
                b = self._json()
                bom = self._bom(b)
                refresh = [] if b.get("refresh") is True else _list_of_str(b.get("refresh") or None, "refresh")
                return self._send(200, jobs.start(self._librarian, bom, _list_of_str(b.get("sources"), "sources"), refresh, label=bom,
                                                  key=self._plan_key(bom)))
            if u.path == "/api/ai/quote":                         # downloads datasheets (cached) to price them: a job
                bom = self._bom(self._json())
                return self._send(200, jobs.start(self._ai_quote, bom, label=bom))
            if u.path == "/api/ai/read":                          # paid model calls the person approved: a job
                b = self._json()
                bom = self._bom(b)
                return self._send(200, jobs.start(self._ai_read, bom, _usd(b.get("approved_usd")), b.get("over_limit_ok") is True,
                                                  b.get("price_unknown_ok") is True, b["looks"] if isinstance(b.get("looks"), bool) else None,
                                                  label=bom, key=self._plan_key(bom)))
            if u.path == "/api/style/guide":                      # the model writes the guide: a job
                b = self._json()
                return self._send(200, jobs.start(self._style_guide, _usd(b.get("approved_usd")), b.get("over_limit_ok") is True,
                                                  b.get("price_unknown_ok") is True, _str(b.get("model"), "model", True) or None,
                                                  label="house style"))
            if u.path == "/api/resolve/candidates":               # may fetch KiCad library files: a background job
                b = self._json()
                bom, part = self._bom(b), _str(b.get("part"), "part")
                ws.held_parts(bom)                                # no plan yet: answer now, not from the job
                return self._send(200, jobs.start(self._candidates, bom, part, b.get("kind") or None,
                                                  b.get("limit") or 10, label=part))
            if u.path == "/api/rules/propose":                    # reads library folders the person names: a job
                b = self._json()
                paths, a365 = _strs(b.get("paths"), "paths"), _strs(b.get("a365"), "a365")
                choices = b.get("choices") or {}
                if not isinstance(choices, dict):
                    raise ValueError("choices must map setting keys to values")
                return self._send(200, jobs.start(self._propose, paths, a365, choices, label="library rules"))
            if u.path == "/api/style/learn":                      # scans library folders, maybe asks the model: a job
                b = self._json()
                return self._send(200, jobs.start(self._learn_style, _strs(b.get("paths"), "paths"),
                                                  _strs(b.get("direction"), "direction"), b.get("ai") is True,
                                                  _str(b.get("model"), "model", True) or None, label="house style"))
            if u.path == "/api/altium365/workspaces":             # read-only network call, no lock
                self._json()
                return self._send(200, ws.altium365_workspaces())
            actions = {
                "/api/footprint/approve": lambda b: ws.approve_footprint(b["spec"], b.get("density"), bool(b.get("overwrite"))),
                "/api/export/dblib": lambda b: ws.export_dblib(self._bom(b, True)),
                "/api/export/kicad": lambda b: ws.export_kicad(self._bom(b, True), install=b.get("install") is True),
                "/api/altium365/plan": lambda b: ws.altium365_plan(self._bom(b, True)),
                "/api/release-check": lambda b: ws.release_check(self._bom(b), _names(b.get("allow")), _names(b.get("unallow")),
                                                                 _str(b.get("user"), "user", True),
                                                                 reason=_str(b.get("reason"), "reason", True) or ""),
                "/api/resolve/held": lambda b: ws.held_parts(self._bom(b)),
                "/api/resolve/choose": lambda b: ws.choose_part(self._bom(b), _str(b.get("part"), "part"), b.get("kind"),
                                                                _str(b.get("id"), "id"), b.get("pin_map") or None,
                                                                self._who(b)),
                "/api/approvals/status": lambda b: ws.approval_status(self._bom(b)),
                "/api/approvals/decide": self._decide,
                "/api/change/history": lambda b: ws.part_history(self._bom(b), _str(b.get("part"), "part")),
                "/api/change/decide": self._change_decide,
                "/api/change/revert": lambda b: ws.revert_part(self._bom(b), _str(b.get("part"), "part"), b.get("revision"),
                                                               _str(b.get("user"), "user"), _str(b.get("comment"), "comment", True)),
                "/api/dedupe": lambda b: ws.find_duplicates(self._bom(b), b.get("merge") is True),
                "/api/rules/save": lambda b: ws.save_rules(_str(b.get("text"), "text"), b.get("overwrite") is True),
                "/api/style/direction": lambda b: ws.style_direction(_str(b.get("text"), "text", True) or None,
                                                                     b.get("clear") is True),
                "/api/altium365/push": lambda b: ws.altium365_push(self._bom(b, True),
                                                                   _str(b.get("workspace"), "workspace", True),
                                                                   dry_run=b.get("dry_run", True) is not False),
            }
            if u.path in actions:
                b = self._json()
                if u.path in QUEUED:
                    return self._send(200, self._or_queue(lambda: actions[u.path](b), self._bom(b)))
                with write_lock:
                    return self._send(200, actions[u.path](b))
            return self._send(404, {"error": "not found"})

        def _or_queue(self, fn, bom):
            """Run fn now; while another run holds the library lock (a librarian run here or from the command line,
            a publisher), queue it instead: a job that waits for the lock and then applies it, reported like any job.
            The person's action is never refused or lost for that, and no request waits for the run. While this
            server's own librarian job runs on the plan, it is queued at once (that run may not hold the lock yet)."""
            key = self._plan_key(bom)
            queue = lambda folder: dict(jobs.start(self._when_free, fn, folder, key, label=WAITING), queued=True,
                                        waiting=WAITING)
            if jobs.running(key):
                return queue(ws._librarian_dir(ws._bom_path(bom)))
            try:
                with write_lock:
                    return fn()
            except LibraryBusy as e:
                return queue(e.folder)

        @staticmethod
        def _when_free(fn, folder, key, progress=None):
            from .. import ledger as LG
            while True:
                progress(0, 0, WAITING)                       # (raises Cancelled once Stop was pressed)
                if jobs.running(key):                         # this server's librarian job on the plan
                    time.sleep(0.25)
                    continue
                try:
                    LG.unlock(LG.lock(folder, wait=1))       # the run let go of the library
                except LG.LedgerError:
                    continue
                try:
                    with write_lock:
                        progress(0, 0, "applying it now")
                        return fn()
                except LibraryBusy:                           # taken again in between: wait on
                    continue

        def _who(self, b):
            """Who did it: the name typed in the page, else this computer's user (git config / login name)."""
            typed = b.get("user") if isinstance(b.get("user"), str) else ""
            return typed.strip()[:120] or local_who(ws.root)

        def _change_decide(self, b):
            return ws.decide_change(self._bom(b), _str(b.get("part"), "part"), b.get("decision"),
                                    _str(b.get("user"), "user"), _str(b.get("comment"), "comment", True),
                                    _str(b.get("role"), "role", True), _str(b.get("digest"), "digest", True))

        def _decide(self, b):
            return ws.approve_part(self._bom(b), _str(b.get("part"), "part"), b.get("decision"),
                                   _str(b.get("user"), "user"), _str(b.get("role"), "role", True),
                                   _str(b.get("comment"), "comment", True))

        # ---------------------------------------------------------- jobs
        @staticmethod
        def _librarian(bom, sources, refresh, progress=None):
            # never a paid model call here: parts that need a datasheet read come back priced ("ai"), see /api/ai/read
            return _final_lines(progress, ws.librarian_run(bom, sources, (), refresh, _part_lines(progress), ai=False, offer=True))

        @staticmethod
        def _ai_quote(bom, progress=None):
            if progress:
                progress(0, 0, "pricing the datasheet reads")
            return {"ai": ws.ai_quote(bom, offer=True)}

        @staticmethod
        def _ai_read(bom, approved, over_ok, unknown_ok, looks=None, progress=None):
            return _final_lines(progress, ws.ai_read(bom, approved, over_ok, unknown_ok, progress=progress, looks=looks))

        @staticmethod
        def _style_guide(approved, over_ok, unknown_ok, model, progress=None):
            return ws.style_guide(approved, over_ok, unknown_ok, model, progress)

        @staticmethod
        def _demo(bom, progress=None):
            """Triage, then fill the library from the built-in standard parts only (no network, no API key)."""
            t = ws.triage(bom, _line_lines(progress, "Checking the BOM"), lock=write_lock, offline=True)   # as `ecadlib demo`
            progress.line("__triage", state="done", text=f"BOM checked: {len(t['rows'])} lines")
            r = _final_lines(progress, ws.librarian_run(bom, ["standard"], (), None, _part_lines(progress), ai=False,
                                                        offline=True))
            return dict(r, triage=t)

        @staticmethod
        def _candidates(bom, part, kind, limit, progress=None):
            return ws.part_candidates(bom, part, kind, limit, progress)

        @staticmethod
        def _propose(paths, a365, choices, progress=None):
            return ws.propose_rules(paths, a365, choices, progress)

        @staticmethod
        def _learn_style(paths, direction, ai, model, progress=None):
            return ws.learn_house_style(paths, direction, ai, model, progress, ask_first=True)   # the guide: /api/style/guide

        @staticmethod
        def _triage(bom, progress=None):
            t = ws.triage(bom, _line_lines(progress), lock=write_lock)   # lock only while reports are written
            for r in t["rows"]:
                progress.line(f"line {r['line']}", state="done", text=f"{r['line']}/{len(t['rows'])} "
                              f"{r.get('mpn') or r.get('value') or r.get('designator') or ''}  {_triage_word(r.get('status'))}")
            return t

        def _error(self, e):
            if not isinstance(e, EXPECTED):
                traceback.print_exc()
                _save_bug(f"web UI: {urlparse(self.path).path}", e)
            code = 409 if isinstance(e, FileExistsError) else 403 if isinstance(e, PermissionError) else 400
            return self._send(code, {"error": _msg(e, ws.root)})

    return H


class Server(NoLookupBind, ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128                               # a burst of requests must queue, not get connection resets

    def handle_error(self, request, client_address):
        e = sys.exc_info()[1]
        if isinstance(e, (ConnectionError, TimeoutError, socket.timeout)):
            return                                          # dropped clients: not worth a traceback
        super().handle_error(request, client_address)


def make_server(ws, host="127.0.0.1", port=0, access=None):
    """The UI server (not started). srv.access: this run's key and sessions (ecadlib.ui.access)."""
    host = host.strip("[]")
    cls = type("Server6", (Server,), {"address_family": socket.AF_INET6}) if ":" in host else Server   # --host ::1
    srv = cls((host, port), make_handler(ws, access))
    srv.jobs = srv.RequestHandlerClass.job_runner
    srv.access = srv.RequestHandlerClass.access_
    return srv


def start_text(url, path, root, key, browser, tty):
    """What `ecadlib ui` prints when it starts. `key` is a one-time ticket (review 2026-11-25 F5: the run's own key
    in a terminal ends up in scrollback, tmux and session logs and lets in any number of browsers for the whole run).
    The link is printed only when no browser is opened and a person reads the output (a terminal): never into a log
    file (the Altium / KiCad menu starts `ecadlib ui --no-browser` with its output in the workspace)."""
    out = f"ecadlib UI on {url}{path}  (workspace {root}; Ctrl+C to stop)"
    if browser:
        return out
    if tty:
        return (out + f"\nOpen it with this link. It works once, within {AC.TYPED_S // 60} minutes, so keep it to "
                f"yourself:\n  {AC.with_key(url + path, key)}\nFor another link, run `ecadlib start` on this computer.")
    return out + "\nThe page opens only with this run's key: open it from the Altium / KiCad menu, or with `ecadlib start`."


def open_or_say(link, opener=None, tty=None, say=None):
    """Hand the browser `link` (it carries a one-time key). When no browser opens (an SSH session, Linux with no
    desktop, WSL, a blocked browser), a person at a terminal gets the link to open themselves; a log file (the menus
    run `ecadlib ui` with their output in the workspace) only gets the plain advice, never the key. -> opened?"""
    opener = opener or AC.opener_for(link) or webbrowser.open   # macOS: the key never on a command line
    if tty is None:
        try:
            tty = sys.stdout.isatty()                   # pythonw (the Windows app): no stdout at all
        except (AttributeError, ValueError, OSError):
            tty = False
    say = say or (lambda t: print(t, flush=True))
    try:
        opened = bool(opener(link))
    except Exception:                                   # webbrowser.Error, a broken BROWSER setting: same as not opened
        opened = False
    if not opened:
        if tty and "key=" in link:                     # a plain address would be refused: never offer it as the way in
            say("No web browser could be opened here. Open this link in a browser on this computer (it works once, "
                f"and carries this run's key, so keep it to yourself):\n  {link}")
        else:
            say("No web browser could be opened: open ecadlib from the Altium / KiCad menu, or with `ecadlib start`.")
    return opened


def _loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ecadlib ui", description="ecadlib web UI (local, single user)")
    ap.add_argument("--lib", action="append", default=[], help="KiCad library dir to index (repeatable)")
    ap.add_argument("--workspace", default="ecadlib_workspace")
    ap.add_argument("--providers", help="comma list; default all")
    ap.add_argument("--offline", action="store_true", help="use cached provider responses only")
    ap.add_argument("--host", default="127.0.0.1", help="loopback only (127.0.0.1, ::1, localhost)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--setup", action="store_true", help="open the setup page (AI model and key, Altium / KiCad, folders)")
    a = ap.parse_args(argv)
    if not 0 <= a.port <= 65535:                            # bind() raises OverflowError: a typo, not a bug
        ap.error("--port must be from 0 to 65535")
    from .. import userconfig
    userconfig.apply_env()                                  # kicad-cli on PATH; stored keys are read when needed
    if not _loopback(a.host):
        sys.exit(f"refusing to serve on {a.host}: the UI has no login, so anyone who can reach it could edit the "
                 "workspace and push to Altium 365 with your token. Keep the default 127.0.0.1; to use it from another "
                 "machine, forward the port over SSH (ssh -L 8765:127.0.0.1:8765 host) and open the link that "
                 "`ecadlib ui --no-browser` prints there.")
    ws = Workspace(a.workspace, a.lib, a.providers.split(",") if a.providers else None, a.offline)
    try:
        srv = make_server(ws, a.host, a.port)
    except OSError as e:
        sys.exit(f"can't listen on {a.host}:{a.port} ({e.strerror}); is ecadlib already running? Try --port {a.port + 1}")
    shown = f"[{a.host}]" if ":" in a.host and not a.host.startswith("[") else a.host   # IPv6 literal in a URL
    url, path = f"http://{shown}:{srv.server_address[1]}/", "setup" if a.setup else ""
    AC.publish(srv.server_address[1], srv.access, ws.root)   # this user's menus and a second start find the key there
    tty = sys.stdout.isatty()
    typed = srv.access.ticket(AC.TYPED_S, program=True) if a.no_browser and tty else ""   # a program could have
    # started this one under a terminal of its own: its link answers no request (decision 2026-12-01, X1)
    print(start_text(url, path, ws.root, typed, not a.no_browser, tty), flush=True)
    if not a.no_browser:                    # a thread: a console browser (w3m, lynx) waits for the page we serve below
        threading.Thread(target=open_or_say, args=(AC.with_key(url + path, srv.access.ticket()),), daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        AC.unpublish(srv.server_address[1], srv.access)


if __name__ == "__main__":
    main()
