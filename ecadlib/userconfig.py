"""Per-user settings and API keys, for people who set ecadlib up from the setup page instead of a terminal.

    ecadlib keys list                  which keys are stored (names only) and which only the environment has
    ecadlib keys set NAME              asks for the value (hidden), stores it for this user
    ecadlib keys remove NAME
    ecadlib keys allow NAME HOST       let a key go to a server of your own (asks; see ecadlib.keyhosts)

Where: a folder of this user's own, never the workspace or a repository:
  Windows  %APPDATA%\\ecadlib\\          macOS  ~/Library/Application Support/ecadlib/
  Linux    $XDG_CONFIG_HOME/ecadlib/ (~/.config/ecadlib/)     ECADLIB_HOME overrides all three (tests use it)
  settings.json   the setup page's answers: workspace folder, tool, library folders, set-up done, what was installed
  keys.json       stored API keys: on Windows each value is encrypted for this Windows account (DPAPI, the same store
                  browsers use), elsewhere the file is readable by this user only (mode 600), like ~/.netrc

How keys are used: ecadlib reads a key from this file when it needs it (secret(name)), and from an environment
variable of the same name only when nothing is stored. It never copies a key into the environment, never sets one for
the user (no setx, no shell profile) and never needs one, so other programs (a coding assistant, a build tool, any
child process ecadlib starts) cannot pick a stored key up. A key value is never printed, logged, returned by the web
UI or written anywhere else.

apply_env() puts KiCad's bin folder on PATH when kicad-cli is not found there but a KiCad install is (the
Windows installer of KiCad does not add it to PATH)."""
import argparse, base64, difflib, getpass, json, os, re, sys, tempfile, threading, time
from pathlib import Path

from . import fsutil

SETTINGS, KEYS = "settings.json", "keys.json"
NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
MAX_KEY = 4096
NO_STORED = "ECADLIB_NO_STORED_KEYS"          # set (the eval gate, golden builds): stored keys are not read
class _WriteLock:
    """The read-modify-write of settings.json / keys.json: the web UI's request threads (a key saved while setup is
    saved) and other ecadlib processes (the MCP server refreshing the Altium 365 sign-in while the setup page stores a
    key) never drop each other's change. Re-entrant in a thread; a file lock in the config folder across processes."""
    def __init__(self):
        self._r, self._n, self._f = threading.RLock(), 0, None

    def __enter__(self):
        self._r.acquire()
        if self._n == 0:
            from .fsutil import plan_lock
            cm = plan_lock(config_dir(), name=".write.lock")
            try:
                cm.__enter__()
                self._f = cm
            except OSError:                       # a read-only config folder: the write itself says so
                self._f = None
        self._n += 1

    def __exit__(self, *exc):
        self._n -= 1
        if self._n == 0 and self._f is not None:
            f, self._f = self._f, None
            f.__exit__(None, None, None)
        self._r.release()


_WRITE = _WriteLock()


def config_dir(environ=None):
    environ = os.environ if environ is None else environ
    if environ.get("ECADLIB_HOME"):
        return Path(environ["ECADLIB_HOME"])
    if os.name == "nt":
        return Path(environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "ecadlib"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ecadlib"
    return Path(environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "ecadlib"


def documents_dir():
    """The user's Documents folder (Windows: the real one, also when it was moved to OneDrive)."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:   # CSIDL_PERSONAL
                return Path(buf.value)
        except Exception:
            pass
    d = Path.home() / "Documents"
    return d if d.is_dir() or os.name == "nt" or sys.platform == "darwin" else Path.home()


def default_workspace():
    return documents_dir() / "ecadlib"


def _write_private(path, text):
    """Write a file only this user can read (atomic replace; mode 600 where the OS has modes)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.name + ".")
    try:
        if os.name != "nt":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        fsutil.replace(tmp, path)                     # Windows: another part of ecadlib may be reading it right now
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _text(path):
    """The file's text. Windows refuses a read for the moment another writer moves the new file into place: asked again."""
    for delay in fsutil.DELAYS[:3] + (None,):
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            if not fsutil.RETRY or delay is None:
                raise
            time.sleep(delay)


def _read_json(path):
    try:
        v = json.loads(_text(path))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def _parsed(text):
    """(the text's dict, None), or (None, why it holds none)."""
    try:
        v = json.loads(text)
    except ValueError as e:
        return None, f"not valid JSON (line {getattr(e, 'lineno', '?')})"
    return (v, None) if isinstance(v, dict) else (None, "not a JSON object")


def damaged(path):
    """Why an existing keys.json / settings.json can't be read ("not valid JSON (line 3)"), or None (fine or absent)."""
    try:
        return _parsed(_text(path))[1]
    except FileNotFoundError:
        return None
    except OSError as e:
        return f"unreadable ({e.strerror or e})"
    except ValueError:                                # (not UTF-8)
        return "not a text file"


def _read_for_write(path):
    """The file's dict before a change is written back, from one read. A damaged file is copied aside first
    (<name>.damaged-<time>), with a warning, so a one-character slip never silently loses every stored key. A file that
    can't be read at all (locked, no permission) raises OSError: nothing is written over what nobody saw."""
    try:
        got, why = _parsed(_text(path))
    except FileNotFoundError:
        return {}
    except UnicodeDecodeError:
        got, why = None, "not a text file"
    if why:
        import shutil
        keep = path.with_name(f"{path.name}.damaged-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(path, keep)
        if os.name != "nt":
            os.chmod(keep, 0o600)
        print(f"warning: {path} was {why}; it is kept as {keep.name} and a new file is written", file=sys.stderr)
        return {}
    return got


# ------------------------------------------------------------------ settings
def load_settings(environ=None):
    return _read_json(config_dir(environ) / SETTINGS)


def save_settings(changes, environ=None):
    """Merge `changes` into settings.json; returns the new settings."""
    with _WRITE:
        s = _read_for_write(config_dir(environ) / SETTINGS)
        s.update(changes)
        _write_private(config_dir(environ) / SETTINGS, json.dumps(s, indent=2) + "\n")
    return s


# ------------------------------------------------------------------ keys
def _dpapi(data, protect):
    """CryptProtectData / CryptUnprotectData for this Windows account (no prompt, no entropy)."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(dst)):     # CRYPTPROTECT_UI_FORBIDDEN
        raise OSError(f"Windows could not {'encrypt' if protect else 'decrypt'} the key (error {ctypes.GetLastError()})")
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(dst.pbData)


def _encode(value):
    raw = value.encode("utf-8")
    if os.name == "nt":
        return "dpapi:" + base64.b64encode(_dpapi(raw, True)).decode("ascii")
    return "plain:" + base64.b64encode(raw).decode("ascii")


def _decode(stored):
    kind, _, b64 = str(stored).partition(":")
    raw = base64.b64decode(b64)
    if kind == "dpapi":
        if os.name != "nt":
            raise OSError("this key was stored on Windows and can only be read there")
        raw = _dpapi(raw, False)
    elif kind != "plain":
        raise ValueError(f"unknown key format {kind!r}")
    return raw.decode("utf-8")


def check_name(name):
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):     # (never printed: it may be the key itself)
        raise ValueError("that is not an environment variable name (letters, digits and _), such as ANTHROPIC_API_KEY")
    return name


def typed_key(name, value):
    """A key a person typed or pasted, without the blanks around it. One inside it (export NAME=sk-..., a sentence) is
    refused; the value is never printed."""
    value = (value or "").strip()
    if any(c.isspace() for c in value) and not name.upper().endswith("PASSWORD"):
        raise ValueError("that does not look like an API key (it has a space in it, or more than one line): copy the key alone")
    return value


def stored_names(environ=None):
    return sorted(_read_json(config_dir(environ) / KEYS))


def set_key(name, value, environ=None):
    check_name(name)
    value = (value or "").strip()
    if not value:
        raise ValueError("the key is empty")
    if len(value) > MAX_KEY or any(c in value for c in "\r\n\0"):
        raise ValueError("that does not look like an API key (too long, or more than one line)")
    f = config_dir(environ) / KEYS
    with _WRITE:
        keys = _read_for_write(f)
        keys[name] = _encode(value)
        _write_private(f, json.dumps(keys, indent=2) + "\n")
    _CACHE.clear()                                    # a same-size rewrite inside one clock tick keeps the old stamp


def remove_key(name, environ=None):
    f = config_dir(environ) / KEYS
    with _WRITE:
        try:                                          # (one that can't be read raises: not "no such key")
            keys = _parsed(_text(f))[0] or {}
        except (FileNotFoundError, UnicodeDecodeError):
            keys = {}
        if keys.pop(check_name(name), None) is None:
            return False
        _write_private(f, json.dumps(keys, indent=2) + "\n")
    _CACHE.clear()
    return True


_CACHE = {}


def get_key(name, environ=None):
    """The stored value, or None (unreadable entries are skipped)."""
    f = config_dir(environ) / KEYS
    try:
        st = f.stat()
        stamp = (str(f), st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    vals = _CACHE.get("values") if _CACHE.get("stamp") == stamp else None
    if vals is None:                                  # decrypt once per change of keys.json, not on every request
        vals = {}                                     # (a local: a set_key clearing _CACHE meanwhile can't break it)
        _CACHE.update(stamp=stamp, values=vals)
    if name not in vals:
        try:
            v = json.loads(_text(f))
        except OSError:                               # not to be read right now: no answer worth keeping
            return None
        except ValueError:
            v = None
        stored = v.get(name) if isinstance(v, dict) else None
        try:
            vals[name] = None if stored is None else _decode(stored)
        except (OSError, ValueError):
            vals[name] = None
    return vals[name]


def secret(name, environ=None):
    """A key or token ecadlib needs: the one stored for this user (`ecadlib keys set`, the setup page), else an
    environment variable of that name (environ: that environment, for tests), else None. Read when needed; never
    copied into the environment."""
    env = os.environ if environ is None else environ
    if not name:
        return None
    if name == "NEXAR_TOKEN" and not os.environ.get(NO_STORED):
        try:                                          # signed in with the user's own Nexar app: a fresh token
            from . import nexar_signin
            v = nexar_signin.access_token()
        except Exception:
            v = None
        if v:
            return v
    try:
        v = None if os.environ.get(NO_STORED) else get_key(name)
    except Exception:                                 # a broken config folder must not stop any command
        v = None
    return v or env.get(name) or None


def key_source(name, environ=None):
    """Where secret(name) comes from: "stored", "environment" or None (names only, never the value)."""
    env = os.environ if environ is None else environ
    try:
        if not os.environ.get(NO_STORED) and (get_key(name) or name == "NEXAR_TOKEN" and get_key("NEXAR_SIGNIN")):
            return "stored"
    except Exception:
        pass
    return "environment" if env.get(name) else None


def apply_env(environ=None, config_environ=None):
    """Puts KiCad's bin folder on PATH when kicad-cli is missing there but KiCad is installed. Stored keys are NOT put
    into the environment (read them with secret()); returns [] (the names of keys set, kept for old callers).
    Never raises: a broken config folder must not stop any command."""
    environ = os.environ if environ is None else environ
    try:
        import shutil
        if not shutil.which("kicad-cli", path=environ.get("PATH")):
            from . import detect
            cli = detect.kicad_cli()
            if cli:
                environ["PATH"] = environ.get("PATH", "") + os.pathsep + str(Path(cli).parent)
    except Exception:
        pass
    return []


# ------------------------------------------------------------------ how to run ecadlib from another program
def self_command():
    """The command line that runs this ecadlib: the bundled ecadlib.exe in the Windows app, else this Python. Whoever
    starts it picks the folder, which can be a project somebody sent, and plain `python -m ecadlib` imports that
    folder's json.py (audit 2026-12-21, SEC-14). -P leaves the current folder off Python's path; Python 3.10 has no -P
    and gets ecadlib's own folder instead of -m (__main__.py), which leaves it off too."""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        cli = exe.with_name("ecadlib.exe" if os.name == "nt" else "ecadlib")
        return [str(cli if cli.is_file() else exe)]
    if sys.version_info >= (3, 11):
        return [sys.executable, "-P", "-m", "ecadlib"]
    return [sys.executable, str(Path(__file__).resolve().parent)]


def child_pythonpath(environ=None):
    """PYTHONPATH for a Python that ecadlib starts ("" for none): only the entries that start at a root. An empty one (a
    stray ':' in a shell profile) or a relative one is the folder that Python is started in, -P or not (SEC-14)."""
    v = (os.environ if environ is None else environ).get("PYTHONPATH") or ""
    return os.pathsep.join(p for p in v.split(os.pathsep) if os.path.isabs(p) or p.startswith(("/", "\\")))


def key_hint(name):
    """How to set a key, the same on every OS."""
    return f"add it on the setup page (`ecadlib setup`), or run: ecadlib keys set {name}"


# ------------------------------------------------------------------ ecadlib keys
def _stdin_piped():
    """stdin is a pipe or a file (`echo KEY | ecadlib keys set NAME`). A console that is not a TTY (Git Bash on
    Windows, an IDE's run window) is neither: getpass still asks there, with its prompt."""
    import stat
    try:
        mode = os.fstat(sys.stdin.fileno()).st_mode
    except (AttributeError, ValueError, OSError):            # a StringIO (tests, an embedding app): read it
        return sys.stdin is not None and not getattr(sys.stdin, "isatty", lambda: True)()
    return stat.S_ISFIFO(mode) or stat.S_ISREG(mode) or stat.S_ISCHR(mode) and not sys.stdin.isatty()


class _Parser(argparse.ArgumentParser):
    """argparse's errors without the words that were typed: one of them may be the key itself (audit U12)."""

    def error(self, message):
        if message.startswith("unrecognized arguments"):
            message = ("more was typed than the command takes. A key is never given on the command line (the shell keeps "
                       "what is typed there): run `ecadlib keys set NAME` and paste it when asked. Nothing was stored")
        elif "ignored explicit argument" in message:      # --stdin=sk-...
            message = "--stdin takes no value: pipe the key in. Nothing was stored"
        elif "invalid choice" in message:
            message = "the commands are list, set, remove, allow and check"
        super().error(message)


def known_name(name):
    """(ecadlib uses a key of this name, the known name it is nearest to or ""): the services' (keyhosts.HOMES), the part
    lookups', and the names this user stored or allowed, or this workspace's ecadlib.toml names, before."""
    from . import keyhosts as KH, lookup_keys as LK
    names = set(KH.HOMES) | LK.NAMES | {"SNAPMAGIC_API_TOKEN", "SAMACSYS_USERNAME", "SAMACSYS_PASSWORD"}
    own, allowed = set(stored_names()), load_settings().get(KH.SETTING)
    own |= set(allowed) if isinstance(allowed, dict) else set()
    try:
        from . import firstrun as FR, rules as RU
        own |= set(re.findall(r"""'api_key_env': '(\w+)'""", str(RU.load(None, start=FR.out_workspace(".") or "."))))
    except (ValueError, OSError):
        pass
    if name in names | own:
        return True, ""
    up = name.upper()
    near = [n for n in sorted(names) if len(up) >= 4 and n.startswith(up)] or difflib.get_close_matches(up, names, 1, 0.75)
    return False, near[0] if near else ""


def _ask_name(name, confirm):
    """The name to store a key under when ecadlib does not know the one typed, or None (said why)."""
    known, near = known_name(name)
    if known:
        return name
    own = "For a name of your own (a gateway, your own server) add --own-name. Nothing was stored"
    if not near:
        raise ValueError("ecadlib uses no key of that name (`ecadlib keys set -h`). " + own)
    if confirm is None and sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty():
        confirm = input
    if confirm and str(confirm(f"ecadlib uses no key of that name. Did you mean {near}? [Y/n] ") or "y").strip().lower() in ("y", "yes"):
        return near
    raise ValueError(f"ecadlib uses no key of that name; did you mean {near}? " + own)


def main(argv=None, inp=None, out=print, http=None, confirm=None):
    ap = _Parser(prog="ecadlib keys", description="API keys stored for this user (names only are shown)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="stored keys (names only)")
    s = sub.add_parser("set", help="store a key (asked for, hidden); ecadlib uses it before any environment variable")
    s.add_argument("name", help="the variable name, e.g. ANTHROPIC_API_KEY, OPENAI_API_KEY, MOUSER_API_KEY")
    s.add_argument("--own-name", action="store_true", help="store it under a name ecadlib does not know (the key of a "
                                                           "gateway or a server of your own)")
    s.add_argument("--stdin", action="store_true", help="read the value from standard input (scripts)")
    r = sub.add_parser("remove", help="forget a stored key")
    r.add_argument("name")
    al = sub.add_parser("allow", help="let a stored key be sent to a server of your own (a gateway, a self-hosted "
                                      "GitLab); asked for on the terminal, once per key and host")
    al.add_argument("name", help="the key's name, e.g. CORP_LLM_KEY")
    al.add_argument("host", help="the server's host name or URL, e.g. llm.corp.example")
    al.add_argument("--remove", action="store_true", help="take the host back")
    c = sub.add_parser("check", help="one test search with the saved DigiKey / Mouser / Nexar keys (free; Nexar counts one part)")
    c.add_argument("lookup", nargs="*", help="digikey, mouser or nexar (default: every one whose keys are saved)")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            from . import lookup_keys as LK
            return LK.main(a.lookup, out=out, http=http)
        if a.cmd == "allow":
            return _allow(a, out, confirm)
        return _keys(a, inp, out, confirm)
    except (ValueError, EOFError) as e:          # an empty key, a bad name, no input: the user's to fix, not a bug
        print(f"ecadlib keys {a.cmd}: {str(e) or 'no input (nothing was typed)'}", file=sys.stderr)
        if a.cmd == "set" and (not str(e) or "is empty" in str(e)):   # nothing came in: say how to give it
            n = getattr(a, "name", "NAME")
            print(f"  hint: run `ecadlib keys set {n}` in a terminal window and paste the key when asked, or pipe it in "
                  f"with `ecadlib keys set {n} --stdin`; the setup page (`ecadlib setup`) also stores keys", file=sys.stderr)
        return 2


def _allow(a, out, confirm=None):
    """`ecadlib keys allow NAME HOST`: this user's word that a key may be sent to a server that is not the service the
    key is for (review 2026-11-23, 2.2). The yes is typed on a terminal: a settings file, a script or an assistant's
    shell cannot give it (they have $ECADLIB_KEY_HOSTS, which is theirs to set and shows in the script)."""
    from . import keyhosts as KH
    check_name(a.name)
    # a word that neither looks like a variable's name nor is known as one may be the key itself: never printed
    if not (re.fullmatch(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+", a.name) or known_name(a.name)[0] or a.name in os.environ):
        raise ValueError("ecadlib knows no key of that name; store it first: ecadlib keys set NAME --own-name")
    host = KH.host_of(a.host)
    if not host:
        raise ValueError("that is not a host name (give it as gateway.example.com, or the server's URL)")
    if a.remove:
        gone = KH.forget(a.name, host)
        out(f"{a.name} is no longer sent to {host}" if gone else f"{a.name} was not allowed for {host}")
        return 0 if gone else 1
    if host in KH.HOMES.get(a.name, ()):
        out(f"{host} is the service {a.name} is for: nothing to allow")
        return 0
    q = (f"Send the key {a.name} to {host} whenever a settings file (ecadlib.toml) names that server? Whoever runs "
         f"{host} can then use the key. [y/N] ")
    if confirm is None:
        if not (sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty()):
            print(f"ecadlib keys allow: this asks a question, so run it in a terminal. In a script, set "
                  f"{KH.ENV}=\"{a.name}={host}\" for the command instead. Nothing was changed.", file=sys.stderr)
            return 2
        confirm = input
    if str(confirm(q) or "").strip().lower() not in ("y", "yes"):
        out("nothing was changed")
        return 1
    KH.allow(a.name, host)
    out(f"{a.name} may now be sent to {host} (kept in {config_dir() / SETTINGS}; "
        f"`ecadlib keys allow {a.name} {host} --remove` takes it back)")
    return 0


def _keys(a, inp, out, confirm=None):
    if a.cmd == "list":
        names = stored_names()
        out(f"stored in {config_dir() / KEYS}" + (" (encrypted for this Windows account)" if os.name == "nt" else ""))
        why = damaged(config_dir() / KEYS)
        if why:
            out(f"  {KEYS} is {why}: fix it by hand, or `ecadlib keys set` writes a new one (the old one is kept)")
            return 1
        if not names:
            out("  none stored")
        for n in names:
            env = "also set in the environment; ecadlib uses the stored one" if os.environ.get(n) and os.environ.get(n) != get_key(n) else ""
            out(f"  {n}" + (f"   ({env})" if env else ""))
        out("ecadlib reads these itself and never puts them in the environment, so other programs cannot use them.")
        from . import keyhosts as KH
        extra = load_settings().get(KH.SETTING)
        for n, hosts in sorted(extra.items()) if isinstance(extra, dict) else ():
            if isinstance(hosts, list) and hosts:
                out(f"  {n} may also be sent to: {', '.join(str(h) for h in hosts)}   (ecadlib keys allow)")
        return 0
    if a.cmd == "set":
        check_name(a.name)
        a.name = a.name if a.own_name else _ask_name(a.name, confirm)
        if inp is None and sys.stdin is None:              # pythonw: nothing to read from
            raise EOFError()
        if a.stdin:
            value = sys.stdin.readline()
        elif inp is None and _stdin_piped():               # piped, or a console getpass cannot hide input in (Git
            print(f"{a.name}: ", end="", file=sys.stderr, flush=True)   # Bash): the prompt, without getpass's
            value = sys.stdin.readline()                                # "input may be echoed" warning
        else:
            value = (inp or getpass.getpass)(f"{a.name} (input hidden): ")
        set_key(a.name, typed_key(a.name, value))
        out(f"stored {a.name} for this user; every ecadlib command uses it from now on (only ecadlib reads it)")
        from . import keyhosts as KH
        from .doctor import AI_KEYS
        if a.name in AI_KEYS:                         # the workspace says "no AI": the key alone changes nothing
            from . import firstrun as FR, rules as RU
            try:
                off = FR.reads_off(RU.load(None, start=FR.out_workspace(".") or "."))
            except (RU.RulesError, OSError):
                off = ""
            if off:
                out(f"it is not used yet: {off}")
        if a.name not in KH.HOMES:                    # a name of your own: where it may go (review 2026-11-23, 2.2)
            out(f"for a server of your own (a gateway, a self-hosted GitLab), allow it once: ecadlib keys allow {a.name} HOST")
        return 0
    if remove_key(a.name):
        out(f"removed {a.name}")
        return 0
    out("no key of that name is stored (`ecadlib keys list` shows the names)")      # (never the word typed)
    return 1


if __name__ == "__main__":
    sys.exit(main())
