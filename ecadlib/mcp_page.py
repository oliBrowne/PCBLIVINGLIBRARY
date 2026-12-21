"""open_ecadlib_page (MCP tool): ecadlib's own local page for the workspace this MCP server uses, so the person can
answer what only they may answer (ecadlib.confirm: a sign-off, a release anyway, a paid run, a footprint edit) without
a terminal (test audit 2026-12-07: the refusal said to run `ecadlib start --workspace ...`).

- A page this MCP server started earlier for the same workspace is reused: the browser gets a new link to it.
- Else, when an ecadlib of this user already runs for this workspace on a port from 8765 (`ecadlib start`, the
  Altium / KiCad menu), its page is opened with a link asked of it. Such a link is a program's (ecadlib.ui.access):
  the page shows what waits, and the answer is given in the tab that ecadlib opened itself (its window's Open
  ecadlib), which the answer tells the assistant to say.
- Else the page is started here, in this process (launcher.App: 127.0.0.1 only, the first free port from 8765), and
  opened in the default browser. It runs as long as the MCP server does.

Nothing is approved here and nothing on the page is pressed: the call starts or finds the page and hands one link to
the browser. The answer to the assistant carries the plain address only, never the link's one-time key (that key is
not printed, logged or written to stdout either). With no display (SSH, a remote container, Linux without a desktop)
nothing is started: the answer says how the person opens the page themselves."""
import atexit, os, sys, threading
from pathlib import Path
from urllib.parse import quote

from .ui import access as AC

PORT, TRIES = 8765, 20
HOST = "127.0.0.1"                      # never anything else: the page acts as the person
_LOCK = threading.Lock()
_STARTED = {}                           # resolved workspace -> the launcher.App this process started for it


def has_display(environ=None, platform=None):
    """Can a browser window be shown to the person from here? Windows and macOS: yes. Elsewhere only with a desktop
    session (DISPLAY / WAYLAND_DISPLAY); without one Python's webbrowser may pick a text browser, which would run on
    the MCP server's own stdin and stdout."""
    environ = os.environ if environ is None else environ
    platform = platform or sys.platform
    if platform == "darwin" or platform.startswith("win"):
        return True
    return bool(environ.get("DISPLAY") or environ.get("WAYLAND_DISPLAY"))


def browser_opener():
    """The way to hand a link to the person's browser from inside the MCP server, or None when there is none.
    stdin and stdout are the JSON-RPC stream here, so a browser program gets neither (on Linux: xdg-open with
    /dev/null for all three)."""
    import shutil, subprocess, webbrowser
    if webbrowser.open is not AC._STDLIB_OPEN:          # a test's stand-in, or a program embedding ecadlib
        return webbrowser.open
    if not has_display():
        return None
    if sys.platform == "darwin":
        return AC.mac_open                              # the link on osascript's stdin, never on a command line
    if os.name == "nt":
        return webbrowser.open                          # os.startfile: no console, no stdin / stdout
    xdg = shutil.which("xdg-open")
    if not xdg:
        return None

    def run(link):
        try:
            p = subprocess.Popen([xdg, link], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True)
        except OSError:
            return False
        try:
            return p.wait(timeout=10) == 0
        except subprocess.TimeoutExpired:               # some browsers keep xdg-open until they close
            return True
    return run


def _same(a, b):
    try:
        return Path(a).resolve() == Path(b).resolve()
    except (OSError, ValueError, TypeError):
        return False


def _free(port):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((HOST, port))
            return True
        except OSError:
            return False


def find_port(root, port=PORT, tries=TRIES, probe=None, free=None):
    """(port, already running?) for this workspace: an ecadlib of this user that already runs for it, else the first
    free port. An ecadlib of another workspace or another account, and anything else, keeps its port."""
    if probe is None:
        from .altium_menu import probe_ui as probe
    free = free or _free
    first_free = None
    for p in range(port, port + tries):
        what, there = probe(p, HOST, timeout=1.0)
        if what == "ecadlib" and there and _same(there, root):
            return p, True
        if what is None and first_free is None and free(p):
            first_free = p
    if first_free is None:
        raise OSError(f"no free port for the ecadlib page between {port} and {port + tries - 1}")
    return first_free, False


def _start(root, port):
    from .launcher import App
    app = App(root, port, HOST)
    app.start()
    atexit.register(app.stop)                           # the run file goes with the server
    return app


def _request_for(root, request_id=None, part=None):
    """(the waiting request the person should see, or None; a note when the one asked for is not waiting)."""
    from . import confirm as CF
    waiting = CF.pending(root)
    if request_id:
        rid = CF._valid_id(request_id)
        hit = next((r for r in waiting if r["id"] == rid), None) if rid else None
        return hit, None if hit else (f"no request {request_id} is waiting in this workspace (it was answered, or is "
                                      "older than a day); the page shows the ones that are")
    if part:
        def names(r):
            out = []
            for d in (r.get("key") or {}, r.get("show") or {}):
                if isinstance(d, dict):
                    out += [d.get("part")] + list(d.get("parts") or [])
            return {str(n) for n in out if n}
        hit = next((r for r in waiting if str(part) in names(r)), None)
        return hit, None if hit else f"no request about {part} is waiting; the page shows what is"
    return None, None


def open_page(ws_root, request_id=None, part=None, bom=None, port=PORT, opener=None, start=None, probe=None, free=None):
    """Start or find ecadlib's page for this workspace and open it in the person's browser. -> what the assistant
    is told: the plain address (no key), whether a browser was handed the link, and what the person does there."""
    root = Path(ws_root).resolve()
    hit, note = _request_for(root, request_id, part)
    from . import confirm as CF
    waiting = [r["id"] for r in CF.pending(root)]
    anchor = (f"#confirm={hit['id']}" if hit else f"#review={quote(str(bom), safe='')}" if bom
              else "#confirm" if waiting else "")
    opener = opener if opener is not None else browser_opener()
    out = {"workspace": str(root), "waiting": waiting, "opened": False}
    if note:
        out["note"] = note
    if opener is None:
        out["how"] = ("No browser can be opened from where this MCP server runs (no desktop here). Ask the person to "
                      f"run `ecadlib start --workspace {CF._shell(root)}` on this computer (or use the Start menu's "
                      "ecadlib), then answer under Waiting for your answer. Nothing was started.")
        return out
    with _LOCK:
        app = _STARTED.get(str(root))
        if app is not None and app.srv is None:         # stopped since
            _STARTED.pop(str(root), None)
            app = None
        started, theirs = False, False
        if app is None:
            p, running = find_port(root, port, probe=probe, free=free)
            if running:                                 # `ecadlib start` or a menu runs it: a link asked of it
                theirs = True
                link, url = AC.link(p, anchor), f"http://{HOST}:{p}/"
            else:
                app = (start or _start)(root, p)
                _STARTED[str(root)] = app
                started = True
        if app is not None:
            link, url = app.link(anchor), app.url
        try:
            opened = bool(opener(link))
        except Exception:                               # a broken BROWSER setting, webbrowser.Error: not opened
            opened = False
        link = None                                     # (the key goes nowhere else)
        if not opened and started:                      # no page nobody can open: `ecadlib start` gets the port
            _STARTED.pop(str(root), None)
            app.stop()
    out.update({"url": url + anchor, "opened": opened, "started": started, "can_answer": opened and not theirs})
    if not opened:
        out["how"] = ("No browser window could be opened. Ask the person to run `ecadlib start --workspace "
                      f"{CF._shell(root)}` on this computer (or use the Start menu's ecadlib), then answer under "
                      "Waiting for your answer." + (" Nothing was left running." if started else ""))
    elif theirs:
        out["how"] = ("ecadlib was already running for this workspace (started with `ecadlib start` or the Altium / "
                      "KiCad menu), and its page is now open in the person's browser. That tab shows what waits; "
                      "the answer is given in the tab ecadlib opened itself: ask them to press Open ecadlib in the "
                      "small ecadlib window. If ecadlib has no window (a menu started it), they stop it and you call "
                      "open_ecadlib_page again.")
    else:
        out["how"] = ("The ecadlib page is open in the person's browser" + (" at the request" if hit else "") +
                      ". Ask them to answer under Waiting for your answer; you cannot answer it. Call the tool that "
                      "asked again once they have." if waiting else
                      "The ecadlib page is open in the person's browser.")
    out["url_note"] = "the plain address: it opens the page only from the link ecadlib gave the browser"
    return out
