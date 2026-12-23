"""The setup page behind `ecadlib setup` and the desktop app's first run: no terminal, no ecadlib.toml editing.

    ecadlib setup [--workspace W] [--port 8765]     opens the web UI at its setup page

What the page does (each step also works on its own, later):
  1. AI model: pick a provider and a model, paste the API key. The key is stored for this user (ecadlib.userconfig:
     encrypted for the Windows account on Windows) and checked with a free request (the provider's model list); the
     workspace's ecadlib.toml gets [ai] provider / model, never the key. "No AI" writes [ai] paid_reads = false: nothing
     paid is ever started; KiCad-library and standard parts need no key, and the free datasheet reads stay on.
  2. Tools: which of Altium Designer / KiCad is installed (ecadlib.detect), and which one you make libraries for.
  3. Folders: the workspace (default Documents/ecadlib) and your existing library folders, if any.
  4. Add to Altium: writes the "ecadlib" menu script project (ecadlib.altium_menu) into <workspace>/altium-menu, set to
     run this ecadlib, and on Windows with Altium closed puts the menu into Altium's menu bar. Add to KiCad: copies the
     "ecadlib: add part" PCB editor plugin into KiCad's plugin folder for each KiCad found, with this ecadlib's command
     next to it, so it works without PATH changes. Add to Claude Desktop / Claude Code / Codex: the same for an AI
     assistant over MCP (ecadlib.assistant_setup): a preview first, and the assistant's settings are written only when
     the person presses Write it, the old file kept as .ecadlib-bak.
  +. Part lookups (optional): DigiKey, Mouser and Nexar keys, each with its sign-up steps and a Check button that runs
     one test search (ecadlib.lookup_keys).
  5. Altium 365 (optional): the workspace address (saved as [altium365] workspace) and "Sign in to Altium 365", the
     same browser sign-in with your own Nexar app as `ecadlib nexar signin` (ecadlib.nexar_signin), run in the
     background so the page can show when it is done.
Saving writes <workspace>/ecadlib.toml through `ecadlib init`'s own code (rules_infer.propose: it also learns naming
conventions from the library folders given) and the answers to the user's settings.json.

The routes are served by the local web UI (ecadlib/ui/server.py), which checks Host, Origin and this run's key
(ecadlib/ui/access.py) first."""
import argparse, json, os, re, shutil, sys, threading, urllib.parse
from pathlib import Path

from . import __version__, detect, userconfig as UC

RESTART = None          # set by the desktop app (ecadlib.launcher): fn(new workspace) that restarts the server there

# (id, label, ecadlib.toml provider, key variable, models (first = default), where to get a key, note)
PROVIDERS = [
    ("anthropic", "Claude (Anthropic)", "anthropic", "ANTHROPIC_API_KEY",
     [("claude-sonnet-5-6", "the default"), ("claude-opus-5-5", "twice the price, about as accurate in our tests"),
      ("claude-haiku-5-5", "cheapest"), ("claude-opus-5-6", "the newest Opus, twice the price, not measured yet")],
     "https://console.anthropic.com/settings/keys", "Reads datasheet PDFs directly. The default and the best tested."),
    ("openai", "OpenAI", "openai", "OPENAI_API_KEY",
     [("gpt-6.2-sol", "balanced"), ("gpt-6.3-astra", "strongest, four times the price"), ("gpt-6-luna", "cheapest")],
     "https://platform.openai.com/api-keys", ""),
    ("gemini", "Google Gemini", "gemini", "GEMINI_API_KEY",
     [("gemini-4-carbon", "strongest"), ("gemini-3.8-flash", "cheaper")],
     "https://aistudio.google.com/apikey", "Gemini gets datasheet pages as pictures and text, not the PDF."),
    ("openrouter", "OpenRouter (many models, one key)", "openrouter", "OPENROUTER_API_KEY",
     [("anthropic/claude-sonnet-5.6", "the default (or type any id OpenRouter lists)"),
      ("anthropic/claude-opus-5.5", "twice the price, about as accurate in our tests"), ("anthropic/claude-haiku-5.5", "cheapest")],
     "https://openrouter.ai/settings/keys", ""),
    ("bedrock", "Claude on Amazon Bedrock (your AWS account)", "bedrock", "",
     [("claude-haiku-5-5", "cheapest"), ("claude-sonnet-5-5", "balanced"), ("claude-opus-5-5", "most accurate")],
     "https://console.aws.amazon.com/bedrock/",
     "No Anthropic key: signed with your AWS credentials (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY, or an AWS CLI "
     "profile). Set [ai] region in ecadlib.toml, or AWS_REGION."),
    ("ollama", "A model on this computer (Ollama)", "ollama", "",
     [("qwen2.5vl:7b", "type the model name you pulled")],
     "https://ollama.com/download", "Free and private; small local models get extra guide rails and are less accurate."),
    ("none", "No AI for now", "", "", [], "",
     "Nothing paid is ever started. Parts from KiCad's library, EasyEDA/LCSC and ecadlib's standard packages still work, "
     "and an AI assistant you already use can read the datasheets for free. Add a model any time."),
]
EXTRA_KEYS = [("NEXAR_TOKEN", "Altium 365 (Nexar) token", "send parts to an Altium 365 workspace",
               "https://portal.nexar.com/applications")]
TOOLS = ("altium", "kicad", "both")


def _path_text(v):
    """A folder as typed or pasted: spaces around it and one pair of quotes around it go (Windows Explorer's "Copy as
    path" gives "C:\\Users\\me\\libs" with the quotes)."""
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        v = v[1:-1].strip()
    return v


def _provider(pid):
    p = next((p for p in PROVIDERS if p[0] == pid), None)
    if p is None:
        raise ValueError(f"unknown AI provider {pid!r}")
    return p


def _ws_rules_raw(ws_root):
    from . import rules as RU
    f = Path(ws_root) / "ecadlib.toml"
    try:
        return RU.parse_text(RU.read_file(f), f.name) if f.is_file() else {}
    except (OSError, RU.RulesError):
        return {}


def ws_libs(ws_root):
    """The library folders saved on the setup page: [setup] libs of <workspace>/ecadlib.toml (a relative one starts at
    the workspace, as the default --lib does). The desktop app and `ecadlib setup` start the web UI with them."""
    libs = (_ws_rules_raw(ws_root).get("setup") or {}).get("libs")
    out = []
    for x in libs if isinstance(libs, list) else []:
        if isinstance(x, str) and x.strip():
            p = Path(x.strip()).expanduser()
            out.append(str(p if p.is_absolute() else Path(ws_root).resolve() / p))
    return out


def current_ai(raw):
    """(provider id, model) the workspace's ecadlib.toml names; ("anthropic", default) when it names none."""
    ai = raw.get("ai") or {}
    prov = str(ai.get("provider") or "anthropic")
    model = str(ai.get("model") or (raw.get("datasheet") or {}).get("model") or "")
    order = (raw.get("sources") or {}).get("order")
    if ai.get("paid_reads") is False or isinstance(order, list) and "datasheet" not in order:   # (as "none" was written
        return "none", ""                                                                    # until 2026-12)
    pid = next((p[0] for p in PROVIDERS if p[2] == prov), "anthropic" if prov == "anthropic" else "openrouter")
    return pid, model or (_provider(pid)[4][0][0] if _provider(pid)[4] else "")


def _key_row(name, label, why, url, environ):
    src = UC.key_source(name, environ)
    return {"name": name, "label": label, "why": why, "url": url, "stored": src == "stored",
            "set": bool(src), "from_env": src == "environment"}


def state(ws_root, environ=None):
    """Everything the setup page shows. Never contains a key value."""
    from . import lookup_keys as LK
    environ = os.environ if environ is None else environ
    s = UC.load_settings()
    raw = _ws_rules_raw(ws_root)
    st = raw.get("setup") or {}
    pid, model = current_ai(raw)
    found = detect.summary()
    tool = st.get("tool") or s.get("tool") or ("both" if found["altium"] and found["kicad"] else "kicad"
                                                 if found["kicad"] and not found["altium"] else "altium" if found["altium"] else "both")
    keys = [_key_row(p[3], f"{p[1]} API key", "the datasheet reader and visual check", p[5], environ)
            for p in PROVIDERS if p[3]]
    keys += [_key_row(n, label, why, url, environ) for n, label, why, url in EXTRA_KEYS]
    return {"version": __version__, "workspace": str(Path(ws_root).resolve()),
            "default_workspace": str(UC.default_workspace()), "done": bool(s.get("setup_done")),
            "frozen": bool(getattr(sys, "frozen", False)), "platform": sys.platform,
            "tool": tool, "libs": [str(x) for x in (st.get("libs") or s.get("libs") or [])],
            "ai": {"provider": pid, "model": model},
            "providers": [{"id": p[0], "label": p[1], "key": p[3], "models": [{"id": m, "note": n} for m, n in p[4]],
                           "key_url": p[5], "note": p[6]} for p in PROVIDERS],
            "keys": keys, "detected": found, "installed": s.get("installed") or {},
            "lookups": LK.state(environ), "altium365": a365_state(raw),
            "can_restart": RESTART is not None, "config_dir": str(UC.config_dir()),
            "mcp_cap_usd": _mcp_cap()}


def _mcp_cap():
    from . import confirm as CF
    return CF.own_cap()


# ------------------------------------------------------------------ saving
def save(ws_root, b):
    """Apply the page's answers: {workspace, tool, libs, provider, model}. Returns {saved, workspace, restart, toml}.
    A different workspace than the running one is created and gets the ecadlib.toml; restart says the server must
    move there (the desktop app does it; `ecadlib ui` users restart it with --workspace)."""
    from . import rules_infer as RI, rules as RU
    tool = b.get("tool") or "both"
    if tool not in TOOLS:
        raise ValueError(f"tool must be one of {', '.join(TOOLS)}")
    libs = b.get("libs") or []
    if not isinstance(libs, list) or not all(isinstance(x, str) for x in libs) or len(libs) > 50:
        raise ValueError("libs must be a list of folders")
    libs = [str(Path(_path_text(x)).expanduser().resolve()) for x in libs if _path_text(x)]   # the folder checked below,
                                                                                       # not one under the workspace
    missing = [x for x in libs if not Path(x).is_dir()]
    if missing:
        raise ValueError(f"library folder not found: {missing[0]}")
    ws = b.get("workspace") or str(ws_root)
    if not isinstance(ws, str) or len(ws) > 500:
        raise ValueError("bad workspace folder")
    ws = Path(_path_text(ws)).expanduser()
    if not ws.is_absolute():
        raise ValueError("give the workspace as a full path, e.g. " + str(UC.default_workspace()))
    if ws.exists() and not ws.is_dir():
        raise ValueError(f"{ws} is a file, not a folder")
    if ws.resolve() != Path(ws_root).resolve():
        _not_settings(ws)
    p = _provider(b.get("provider") or "anthropic")
    model = str(b.get("model") or (p[4][0][0] if p[4] else "")).strip()
    from .llm import MODEL_RE
    if p[0] != "none" and not MODEL_RE.fullmatch(model):
        raise ValueError("pick or type a model name")
    cfg = UC.config_dir()                       # settings.json is written last: a save that cannot finish changes nothing
    try:
        cfg.mkdir(parents=True, exist_ok=True)
        ok = os.access(cfg, os.W_OK)
    except OSError:
        ok = False
    if not ok:
        raise PermissionError(f"ecadlib's settings folder {cfg} cannot be written (permission denied), so nothing was "
                              "changed; fix its permissions, or set ECADLIB_HOME to a folder you can write")
    try:
        ws.mkdir(parents=True, exist_ok=True)
    except OSError as e:                        # a drive that is not there, a folder the account cannot write
        raise ValueError(f"cannot make the workspace folder {ws} ({e.strerror or type(e).__name__}): pick a folder "
                         f"you can write, e.g. {UC.default_workspace()}") from None
    order = (_ws_rules_raw(ws).get("sources") or {}).get("order")   # the person's order: the page only sets the
    order = list(order if isinstance(order, list) else RU.DEFAULTS["sources"]["order"])   # datasheet reader
    old_ai = _ws_rules_raw(ws).get("ai") or {}
    if p[0] == "none":                          # nothing paid, a setting of its own: the free reads need datasheet in
        extra_ai = {"paid_reads": False}        # the order (audit 2026-12-21, U4), which stays as the person has it
        from .llm import server_of, is_local
        if is_local((server_of({"ai": old_ai}) or {}).get("base_url")):   # a local model costs nothing: named no more
            extra_ai.update({"provider": "anthropic"}, **{k: "" for k in ("model", "base_url", "api_key_env") if old_ai.get(k)})
    else:
        if "datasheet" not in order:
            order.append("datasheet")
        extra_ai = {"provider": p[2], "model": model}
        extra_ai.update({k: "" for k in ("base_url", "api_key_env") if old_ai.get(k)})   # a preset brings its own
        if old_ai.get("paid_reads") is False:
            extra_ai["paid_reads"] = True
    extra = {"setup": {"tool": tool, "libs": libs, "workspace": "."}, "sources": {"order": order}, "ai": extra_ai}
    if "a365_workspace" in b:                   # only when the page sends it: an older page keeps what is there
        extra["altium365"] = {"workspace": a365_address(b["a365_workspace"])}
    out = ws / "ecadlib.toml"
    prop = RI.propose([x for x in libs] or [], existing=out, extra=extra)
    if prop["errors"]:
        raise ValueError("; ".join(prop["errors"]))
    res = RI.save(prop["toml"], out, overwrite=True)
    UC.save_settings({"workspace": str(ws), "tool": tool, "libs": libs, "setup_done": True})
    moved = ws.resolve() != Path(ws_root).resolve()
    return {"saved": True, "workspace": str(ws.resolve()), "restart": moved, "can_restart": RESTART is not None,
            "toml": str(out), "backup": res.get("backup"), "learned": len(prop["settings"])}


def _not_settings(ws):
    """The workspace never moves to ecadlib's settings folder, into it, or to a folder that holds it (review
    2026-11-23, 2.1): every file under the workspace can be downloaded through the page, and the stored keys are
    in the settings folder."""
    from .ui import access as AC
    if AC.no_workspace(ws):
        raise ValueError(f"{ws} is, or holds, ecadlib's own settings folder ({UC.config_dir()}), where your keys are "
                         f"kept: pick another folder for the workspace, e.g. {UC.default_workspace()}")


def restart(ws):
    if not isinstance(ws, (str, Path)) or len(str(ws)) > 500 or "\0" in str(ws) \
            or not Path(_path_text(str(ws))).expanduser().is_absolute():
        raise ValueError("give the workspace as a full path, e.g. " + str(UC.default_workspace()))
    ws = Path(_path_text(str(ws))).expanduser()
    _not_settings(ws)
    if not ws.is_dir():                         # save() makes it: a folder that is not there is a typo, not a move
        raise ValueError(f"workspace folder not found: {ws}; save the setup first")
    if RESTART is None:
        raise ValueError(f"restart ecadlib with: ecadlib ui --workspace \"{ws}\"")
    RESTART(str(ws))
    return {"restarting": True, "workspace": str(ws)}


# ------------------------------------------------------------------ keys
def store_key(b):
    name, value = b.get("name"), b.get("value")
    from . import lookup_keys as LK
    allowed = {p[3] for p in PROVIDERS if p[3]} | {k[0] for k in EXTRA_KEYS} | LK.NAMES
    if name not in allowed:
        raise ValueError(f"{name!r} is not a key this page stores; use `ecadlib keys set NAME` for others")
    if not isinstance(value, str):
        raise ValueError("no key given")
    UC.set_key(name, UC.typed_key(name, value))   # read from the store when needed: never put into the environment
    return {"stored": name}


def forget_key(b):
    name = b.get("name")
    UC.check_name(name if isinstance(name, str) else "")
    gone = UC.remove_key(name)
    return {"removed": gone, "still_in_env": bool(os.environ.get(name))}


def check_key(b, get=None):
    """A free request that proves the key works: the provider's model list. -> {ok, message}. Sends the key only to
    that provider's own address. b["key"]: a key pasted but not saved yet (checked instead of the stored one)."""
    p = _provider(b.get("provider") or "anthropic")
    if p[0] == "none":
        return {"ok": True, "message": "no AI chosen: nothing to check"}
    from . import llm as LL
    base = "https://api.anthropic.com/v1" if p[2] == "anthropic" else LL.PRESETS[p[2]][0]
    pasted = b.get("key").strip() if isinstance(b.get("key"), str) else ""
    if len(pasted) > 1000 or any(c.isspace() for c in pasted):
        return {"ok": False, "message": f"that is not a {p[1]} key: copy it again from {p[5]}"}
    key = (pasted or UC.secret(p[3])) if p[3] else None
    if p[3] and not key:
        return {"ok": False, "message": f"no key yet: paste your {p[1]} key above"}
    kw = {}
    if get is None:
        import requests
        get = requests.get
        kw["allow_redirects"] = False               # requests takes only Authorization off a redirect to another
    headers = ({"x-api-key": key, "anthropic-version": "2023-06-01"} if p[2] == "anthropic"
               else {"Authorization": f"Bearer {key}"} if key else {})
    try:
        r = get(base.rstrip("/") + "/models", headers=headers, timeout=15, **kw)   # host: x-api-key would go along
    except Exception as e:
        where = "is Ollama running? Start it, then try again" if p[0] == "ollama" else "check the internet connection or proxy"
        return {"ok": False, "message": f"could not reach {base} ({type(e).__name__}): {where}"}
    code = getattr(r, "status_code", 0)
    if code in (401, 403):
        return {"ok": False, "message": f"{p[1]} refused the key ({code}): copy it again from {p[5]}"}
    if code != 200:
        return {"ok": False, "message": f"{p[1]} answered {code}; the key may still be fine, try again later"}
    model = str(b.get("model") or "")
    try:
        ids = {m.get("id") or m.get("name") for m in (r.json().get("data") or r.json().get("models") or [])}
    except Exception:
        ids = set()
    if model and ids and model not in ids and p[0] in ("ollama",):
        return {"ok": False, "message": f"Ollama has no model {model}: run `ollama pull {model}` first"}
    return {"ok": True, "message": (f"{p[1]} accepted the key" + (": press Save to keep it" if pasted else "")) if key
            else f"{p[1]} answered"}


def lookup_check(b):
    """The Part lookups card's Check: one test search with the saved DigiKey / Mouser / Nexar keys."""
    from . import lookup_keys as LK
    pid = b.get("id")
    return LK.check(pid if isinstance(pid, str) else "")


# ------------------------------------------------------------------ Altium 365
_SIGNIN = {}                    # the sign-in started from this page: {state: waiting|done|error|cancelled, url,
                                # message, attempt}
_SIGNIN_LOCK = threading.Lock()


def a365_address(v):
    """The Altium 365 workspace address as typed on the page: "" (none), or https://<host>/ ; ValueError otherwise.
    An address copied from the browser while a page of the workspace is open (https://acme.365.altium.com/projects)
    is the workspace's own address: Nexar knows the workspace by https://<host>/ only."""
    if not isinstance(v, str) or len(v) > 300:
        raise ValueError("the Altium 365 workspace address must be a web address such as https://yourcompany.365.altium.com/")
    v = v.strip()
    if not v:
        return ""
    bad = ValueError(f"{v!r} is not an Altium 365 workspace address: copy it from your browser, e.g. "
                     "https://yourcompany.365.altium.com/")
    if any(c.isspace() or ord(c) < 32 for c in v):
        raise bad
    u = urllib.parse.urlsplit(v)
    try:
        port = u.port
    except ValueError:
        raise bad from None
    if u.scheme != "https" or not u.hostname or "@" in u.netloc or not re.fullmatch(r"[A-Za-z0-9.-]+", u.hostname):
        raise bad                               # user:password@ would be kept in ecadlib.toml as plain text
    return f"https://{u.hostname.lower()}" + (f":{port}" if port else "") + "/"


def a365_state(raw):
    """What the page shows about Altium 365. Never a token, a refresh token or the app's secret."""
    from . import nexar_signin as NS
    with _SIGNIN_LOCK:
        sg = {k: _SIGNIN[k] for k in ("state", "url", "message") if k in _SIGNIN} or None
    return {"workspace": str((raw.get("altium365") or {}).get("workspace") or ""), "signed_in": NS.signed_in(),
            "app_stored": bool(UC.secret("NEXAR_CLIENT_ID") and UC.secret("NEXAR_CLIENT_SECRET")),
            "redirect": NS.redirect_uri(), "signin": sg}


def _waiting():
    """{url, waiting: True} of the sign-in this page is waiting on, or None. Call with _SIGNIN_LOCK held."""
    return {"url": _SIGNIN.get("url"), "waiting": True} if _SIGNIN.get("state") == "waiting" else None


def start_nexar_signin(b, wait=10):
    """Start the browser sign-in in the background; -> {url, waiting} once the sign-in listens for the browser.
    b: {client_id, client_secret} of the person's Nexar app, or nothing to use the stored app. Pressed again while one
    is waiting (another tab too): the same sign-in (its address), not a second one on the same port."""
    from . import nexar_signin as NS
    cid = b.get("client_id") if isinstance(b.get("client_id"), str) else ""
    sec = b.get("client_secret") if isinstance(b.get("client_secret"), str) else ""
    cid, sec = cid.strip(), sec.strip()
    if not (cid and sec):
        cid, sec = UC.secret("NEXAR_CLIENT_ID") or "", UC.secret("NEXAR_CLIENT_SECRET") or ""
    problem = None
    if not (cid and sec):
        problem = ("paste your Nexar app's client ID and client secret first (portal.nexar.com > your app > "
                   "Authorization)")
    elif len(cid) > 200 or len(sec) > 500 or any(c.isspace() for c in cid + sec):
        problem = "that does not look like a Nexar client ID and secret: copy them again from portal.nexar.com"
    ready, me, stop, stopped = threading.Event(), object(), threading.Event(), threading.Event()
    with _SIGNIN_LOCK:                          # a sign-in just signed out of (another tab) may still hold the port
        prev = _SIGNIN.get("stopped") if _SIGNIN.get("state") != "waiting" else None
    if prev is not None:
        prev.wait(5)
    with _SIGNIN_LOCK:                          # "is one waiting?" and "this one waits now" in one step
        if _waiting():
            return _waiting()
        if problem:
            raise ValueError(problem)
        _SIGNIN.clear()
        _SIGNIN.update(state="waiting", message="waiting for the browser sign-in", attempt=me, stop=stop,
                       stopped=stopped)

    def opened(url):                            # the sign-in listens now: the page opens the address itself
        with _SIGNIN_LOCK:
            if _SIGNIN.get("attempt") is me:
                _SIGNIN["url"] = url
        ready.set()
        return True

    def run():
        try:
            try:
                got = NS.signin(cid, sec, open_browser=opened, out=lambda *a: None, timeout=300, cancel=stop)
            finally:
                stopped.set()                   # the redirect port is free again: a new sign-in can listen on it
            msg = ("signed in to Altium 365; ecadlib keeps the sign-in fresh by itself" if got.get("refresh") else
                   "signed in to Altium 365, but Nexar gave no refresh token: allow offline access for your app, "
                   "or sign in again when it runs out")
            res = {"state": "done", "message": msg}
        except Exception as e:                  # SigninError, a network error: the reason, never a secret
            res = {"state": "error", "message": str(e) or type(e).__name__}
        with _SIGNIN_LOCK:
            if _SIGNIN.get("attempt") is me and _SIGNIN.get("state") == "waiting":
                _SIGNIN.update(res)
                _SIGNIN.pop("url", None)
            elif res["state"] == "done":        # signed out while the browser was still open: keep it signed out
                NS.signout()
        ready.set()
    threading.Thread(target=run, daemon=True, name="ecadlib-nexar-signin").start()
    ready.wait(wait)
    with _SIGNIN_LOCK:
        if _SIGNIN.get("attempt") is me and _SIGNIN.get("state") == "error":
            raise ValueError(_SIGNIN["message"])
        return {"url": _SIGNIN.get("url"), "waiting": _SIGNIN.get("state") == "waiting"}


def nexar_signout(b):
    """Forget the sign-in. A sign-in still waiting for the browser is cancelled: if the browser finishes it later,
    its tokens are dropped again."""
    from . import nexar_signin as NS
    with _SIGNIN_LOCK:
        was_waiting = bool(_waiting())
        stop, stopped = _SIGNIN.get("stop"), _SIGNIN.get("stopped")
        _SIGNIN.clear()
        if was_waiting:
            _SIGNIN.update(state="cancelled", message="signed out; the sign-in still open in the browser was cancelled",
                           stopped=stopped)     # a Sign in meanwhile waits for it to free the port
        gone = bool(NS.signout())
    if was_waiting and stop is not None:        # stop listening on the redirect port, so Sign in works again at once
        stop.set()
        stopped.wait(5)
    return {"signed_out": gone}


# ------------------------------------------------------------------ add to Altium / KiCad
def _record_install(kind, value):
    with UC._WRITE:                             # Add to Altium and Add to KiCad at once: both are kept
        inst = dict(UC.load_settings().get("installed") or {})
        inst[kind] = value
        UC.save_settings({"installed": inst})


def altium_command(cmd):
    """The words that run this ecadlib -> the menu's command= value, as cmd.exe takes it: the program's path always in
    quotes (a space, as in C:\\Program Files or a user name, and & ( ) ^ all end an unquoted word), the other words
    quoted when they need it. A path Altium's .ini cannot carry as it is (not plain ASCII) goes in its 8.3 short form."""
    from . import altium_menu as AM
    words = [str(c) for c in cmd]
    if words and not words[0].isascii() and os.name == "nt":
        words[0] = AM._short_path(words[0])
    if any('"' in w for w in words):
        raise ValueError("the path of this ecadlib has a quotation mark in it, which Altium's menu cannot run: "
                         "install ecadlib in a folder without one")
    return " ".join(f'"{w}"' if i == 0 or not re.fullmatch(r"[A-Za-z0-9_.:/\\=+-]+", w) else w
                    for i, w in enumerate(words))


def install_altium_menu(ws_root):
    """Write the Altium menu script project into <workspace>/altium-menu, run by this ecadlib. -> {folder, project,
    steps}. Altium keeps its list of installed script projects to itself, so the last step is one click inside Altium."""
    from . import altium_menu as AM
    ws = Path(ws_root).resolve()
    out = ws / "altium-menu"
    cmd = UC.self_command()
    command = altium_command(cmd)
    # build() names this folder in the menu file on Windows, or leaves that file out when the folder can't go in one
    # (an accented user name): the menu bar below needs no menu file
    rep = AM.build(out, workspace=str(ws), library=str(ws / "altium-library"), command=command)
    ini = out / AM.INI
    _set_ini_command(ini, command)                           # an older build's .ini is kept: point it at this ecadlib
    project = out / AM.PROJECT
    _record_install("altium_menu", str(project))
    bar = {}
    if os.name == "nt":                     # the "ecadlib" menu straight into Altium's top menu bar (Altium closed)
        try:
            bar = AM.install_menu_bar(out)
        except (OSError, ValueError) as e:
            bar = {"error": str(e)}
    res = {"folder": str(out), "project": str(project), "menu_file": str(out / AM.PREFS) if rep.get("menu_file") else None,
           "problems": rep.get("problems") or [], "menu_bar": bar}
    if bar.get("folders") and not bar.get("error"):
        res["steps"] = ["Start Altium Designer and open a schematic or PCB",
                        "The ecadlib menu is in the menu bar, before Window: Add part from MPN, Check this project BOM, "
                        "Open review queue",
                        f"To take it out again: ecadlib altium-menu install-menu --out \"{out}\" --remove"]
    else:
        why = f" ({bar['error']})" if bar.get("error") else ""
        res["steps"] = [f"Close Altium Designer{why}",
                        f"Run: ecadlib altium-menu install-menu --out \"{out}\" (or press Add to Altium here again)",
                        "Start Altium: the ecadlib menu is in the menu bar, before Window."
                        + (f" Without closing Altium: Preferences > Load... with {out / AM.PREFS} (see "
                           "ALTIUM_MENU_README.txt)" if res["menu_file"] else "")]
    return res


def _set_ini_command(ini, command):
    try:
        lines = ini.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    out, done = [], False
    for ln in lines:
        if ln.strip().lower().startswith("command") and "=" in ln and not done:
            from .altium_menu import ini_value     # all in quotes: one more pair, which Altium's reader takes off
            out.append(f"command={ini_value(command)}")
            done = True
        else:
            out.append(ln)
    if done:
        ini.write_text("\n".join(out) + "\n", encoding="utf-8")


def install_kicad_plugin(series=None):
    """Copy the action plugin into KiCad's per-user plugin folder (every KiCad found, or one series). -> {installed:
    [folder], steps}."""
    if series is not None and not (isinstance(series, str) and re.fullmatch(r"\d{1,3}\.\d{1,3}", series)):
        raise ValueError("series must be a KiCad version series such as 8.0")    # it names a folder: no ../ paths
    kicads = [k for k in detect.kicad() if k["series"]]
    if series:
        kicads = [k for k in kicads if k["series"] == series] or [{"series": series}]
    if not kicads:
        raise ValueError("no KiCad found on this computer; install KiCad 7 or newer, then press this again")
    from .kicad_menu import icon_png
    from . import kicad_install as KI                      # the command record, and the schematic editor's entries
    src = Path(__file__).with_name("assets") / "kicad_action_plugin.py"
    done = []
    for k in kicads:
        d = detect.kicad_plugin_dir(k["series"]) / "ecadlib_add_part"
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, d / "__init__.py")
        (d / "ecadlib.png").write_bytes(icon_png(24))
        (d / "ecadlib_cmd.json").write_text(json.dumps({**KI.command_record(UC.self_command()), "ecadlib": __version__},
                                                       indent=2) + "\n",
                                            encoding="utf-8")
        done.append(str(d))
    _record_install("kicad_plugin", done)
    sch, api = {}, {}
    for k in kicads:
        try:
            sch.update(KI.schematic_hooks(UC.self_command(), k["series"], log=lambda *a, **kw: None))
        except (OSError, ValueError) as e:
            sch[k["series"]] = f"not changed: {e}"
        try:
            api.update(KI.api_plugin(UC.self_command(), k["series"], log=lambda *a, **kw: None))
        except (OSError, ValueError) as e:
            api[k["series"]] = f"not changed: {e}"
    steps = ["Close KiCad (all its windows) and start it again (or in the PCB editor: Tools > External Plugins > "
             "Refresh Plugins)",
             "Open a saved board, then press the ecadlib button in the top toolbar (also under Tools > "
             "External Plugins)"]
    if any(v.startswith(("added", "already there")) for v in api.values()):
        steps.append("In the schematic editor (KiCad 9 and newer): the ecadlib button at the right end of the top "
                     "toolbar opens the same window for the open project")
        if any("Enable KiCad API" in v for v in api.values()):
            steps.append("ecadlib turned on Preferences > Plugins > Enable KiCad API: KiCad shows plugin buttons only "
                         "with it on. KiCad saves its settings when it closes: if KiCad was open just now, close it and "
                         "press Add to KiCad again, or the setting is lost")
    if any(v in ("added", "already there") for v in sch.values()):
        steps.append("In the schematic editor: Tools > Generate Legacy Bill of Materials... > ecadlib: check BOM or "
                     "ecadlib: fill library > Generate")
    return {"installed": done, "schematic": sch, "api_plugin": api, "steps": steps}


# ------------------------------------------------------------------ add to Claude Desktop / Claude Code / Codex
def assistant_preview(ws_root, b):
    """What Add to Claude Desktop / Claude Code / Codex would change (ecadlib.assistant_setup). Writes nothing."""
    from . import assistant_setup as AS
    return AS.preview(b.get("client"), ws_root)


def assistant_apply(ws_root, b):
    """The person pressed Write it under that preview: b = {client, digest (the preview's), confirm: true}. Served
    only to a browser session ecadlib opened itself (ui/server.py PERSON_ROUTES), as the page's other answers are."""
    from . import assistant_setup as AS
    if b.get("confirm") is not True:
        raise ValueError("nothing written: press Write it under the preview to change your assistant's settings")
    res = AS.apply(b.get("client"), ws_root, b.get("digest"))
    if res.get("written"):
        _record_install(res["client"], res["path"])
    return res


# ------------------------------------------------------------------ web routes
# Keys and installs are per person, on their own computer. The web UI checks Host, Origin and the run's key (only the
# page ecadlib opened has it) before any of them runs.
GET_ROUTES = {"/api/setup": lambda ws, b: state(ws)}
POST_ROUTES = {"/api/setup": save, "/api/setup/key": lambda ws, b: store_key(b),
               "/api/setup/key/forget": lambda ws, b: forget_key(b), "/api/setup/key/check": lambda ws, b: check_key(b),
               "/api/setup/altium": lambda ws, b: install_altium_menu(ws),
               "/api/setup/kicad": lambda ws, b: install_kicad_plugin(b.get("series")),
               "/api/setup/restart": lambda ws, b: restart(b.get("workspace") or ws),
               "/api/setup/nexar/signin": lambda ws, b: start_nexar_signin(b),
               "/api/setup/nexar/signout": lambda ws, b: nexar_signout(b),
               "/api/setup/lookup/check": lambda ws, b: lookup_check(b),
               "/api/setup/assistant": assistant_preview}
PERSON_ROUTES = {"/api/setup/assistant/apply": assistant_apply}   # writes outside the workspace: a page session only
WRITES = {"/api/setup", "/api/setup/altium"}             # these write into the workspace: under the server's write lock


# ------------------------------------------------------------------ ecadlib setup
def main(argv=None):
    ap = argparse.ArgumentParser(prog="ecadlib setup", description="open the setup page: AI model and key, Altium / "
                                 "KiCad, folders, add ecadlib to Altium and KiCad (no ecadlib.toml editing)")
    ap.add_argument("--workspace", help="workspace folder (default: the one chosen before, else Documents/ecadlib)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    from .ui import server
    ws = a.workspace or UC.load_settings().get("workspace") or str(UC.default_workspace())
    Path(ws).mkdir(parents=True, exist_ok=True)
    return server.main(["--workspace", ws, "--port", str(a.port), "--setup"] + (["--no-browser"] if a.no_browser else [])
                       + [x for lib in ws_libs(ws) for x in ("--lib", lib)])


if __name__ == "__main__":
    sys.exit(main())
