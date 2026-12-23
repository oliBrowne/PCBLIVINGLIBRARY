"""Add ecadlib to an AI assistant from the setup page: Claude Desktop, Claude Code and Codex (MCP over stdio).

    preview(client, ws_root)                  what would change: the file or command, the entry ecadlib adds, what stays
    apply(client, ws_root, digest)            that change, only for the preview the person saw (its digest)

These write outside the workspace, into the assistant's own settings, so nothing is written by a preview. The page
shows the preview and writes only when the person presses Write it there; ui/server.py takes that press only from a
browser session ecadlib opened itself, never with the run's key that a program (or an assistant) can read. The file
as it was is kept next to it first (<name>.ecadlib-bak, as Add to KiCad does). The server runs as this ecadlib
(userconfig.self_command: this Python, or the Windows app's ecadlib.exe) on the setup page's workspace and library
folders.

  Claude Desktop   mcpServers.ecadlib in claude_desktop_config.json; the other servers and settings are kept
  Claude Code      `claude mcp add --scope user ecadlib -- ...`, run only when the claude command is on PATH; otherwise
                   the page shows the command to paste
  Codex            [mcp_servers.ecadlib] in ~/.codex/config.toml (or $CODEX_HOME), merged as text: the person's other
                   tables, keys and comments stay as they are, and the result is read back with tomllib and compared
                   before anything is written (tomllib cannot write TOML)"""
import hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path

from . import progpath as PP

CLIENTS = ("claude_desktop", "claude_code", "codex")
LABELS = {"claude_desktop": "Claude Desktop", "claude_code": "Claude Code", "codex": "Codex"}
NAME = "ecadlib"
CODEX_DEFAULTS = {"startup_timeout_sec": 30, "tool_timeout_sec": 120}   # added when missing; the person's own stay


def server_command(ws_root):
    """The command line the assistant starts: this ecadlib's `mcp`, on the setup page's workspace and library folders
    (absolute: desktop clients start servers from any folder)."""
    from . import easy_setup as ES, userconfig as UC
    ws = str(Path(ws_root).resolve())
    cmd = [str(c) for c in _program() or UC.self_command()] + ["mcp", "--workspace", ws]
    for lib in ES.ws_libs(ws):
        cmd += ["--lib", lib]
    return cmd


def _program():
    """The `ecadlib` command installed with this Python, or None. `python -m ecadlib` imports from the folder it is
    started in first, and Claude Code and Codex start a server in the project's: a requests.py there ran in its place."""
    import sysconfig
    if getattr(sys, "frozen", False):
        return None
    name = "ecadlib.exe" if os.name == "nt" else "ecadlib"
    f = next((d / name for d in (Path(sys.executable).parent, Path(sysconfig.get_path("scripts") or ".")) if (d / name).is_file()), None)
    return [str(f)] if f else None


def _home():
    return Path(os.path.expanduser("~"))


def desktop_config(environ=None, platform=None):
    """claude_desktop_config.json for this user. Windows: %APPDATA%\\Claude, or the Microsoft Store app's own folder
    when only that one is there. Linux has no official Claude Desktop; ~/.config/Claude is where the community builds
    keep it."""
    environ = os.environ if environ is None else environ
    platform = platform or sys.platform
    if platform == "win32":
        roaming = Path(environ.get("APPDATA") or _home() / "AppData" / "Roaming") / "Claude"
        local = Path(environ.get("LOCALAPPDATA") or _home() / "AppData" / "Local") / "Packages"
        store = sorted(local.glob("Claude_*/LocalCache/Roaming/Claude")) if local.is_dir() else []
        folder = store[0] if store and not roaming.is_dir() else roaming
    elif platform == "darwin":
        folder = _home() / "Library" / "Application Support" / "Claude"
    else:
        folder = Path(environ.get("XDG_CONFIG_HOME") or _home() / ".config") / "Claude"
    return folder / "claude_desktop_config.json"


def codex_config(environ=None):
    environ = os.environ if environ is None else environ
    return Path(environ.get("CODEX_HOME") or _home() / ".codex") / "config.toml"


def claude_code_config(environ=None):
    """Where Claude Code keeps its user-scope servers (read only: `claude mcp add` writes it)."""
    environ = os.environ if environ is None else environ
    d = environ.get("CLAUDE_CONFIG_DIR")
    return Path(d) / ".claude.json" if d else _home() / ".claude.json"


def _cmdline(words):
    if os.name == "nt":
        return subprocess.list2cmdline(words)
    import shlex
    return shlex.join(words)


# ------------------------------------------------------------------ reading a file as it is
def _read(path):
    """(text, bom, raw bytes) of a settings file; (None, "", None) when there is none."""
    try:
        raw = Path(path).read_bytes()
    except FileNotFoundError:
        return None, "", None
    bom = "﻿" if raw.startswith(b"\xef\xbb\xbf") else ""
    try:
        return raw.decode("utf-8-sig"), bom, raw
    except UnicodeDecodeError:
        raise ValueError(f"{path} is not UTF-8 text, so ecadlib leaves it alone: add the entry by hand "
                         "(docs/mcp.md shows it)") from None


# ------------------------------------------------------------------ Claude Desktop: JSON
def merge_desktop(text, cmd):
    """The config with mcpServers.ecadlib set to cmd -> (new text, entry). Every other key and server stays; an
    existing ecadlib entry keeps its env. Unchanged text when it already says this."""
    try:
        data = json.loads(text) if text and text.strip() else {}
    except ValueError as e:
        raise ValueError(f"claude_desktop_config.json is not valid JSON ({e}), so ecadlib leaves it alone: fix it in "
                         "Claude Desktop (Settings > Developer > Edit Config) and press this again") from None
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        raise ValueError("claude_desktop_config.json does not look like Claude Desktop's settings (no mcpServers "
                         "object), so ecadlib leaves it alone")
    old = data.get("mcpServers", {}).get(NAME)
    entry = {"command": cmd[0], "args": list(cmd[1:])}
    if isinstance(old, dict) and isinstance(old.get("env"), dict):
        entry["env"] = old["env"]
    if old == entry:
        return text, entry
    new = dict(data)
    new["mcpServers"] = {**data.get("mcpServers", {}), NAME: entry}
    m = re.search(r"^([ \t]+)\"", text or "", re.M)
    indent = m.group(1) if m else 2
    return json.dumps(new, indent=indent, ensure_ascii=False) + "\n", entry


# ------------------------------------------------------------------ Codex: TOML, merged as text
def _toml():
    from .rules import toml_module
    t = toml_module()
    if t is None:
        raise ValueError("reading config.toml needs tomllib (Python 3.11+) or the tomli package")
    return t


def _toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)        # a JSON string is a TOML basic string
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    raise TypeError(type(v).__name__)


def _scan(text):
    """Per line of text (splitlines(keepends=True)): (starts outside any value, column where a comment starts or None).
    A line inside a multi-line string or array is not a place where a header or a key can start."""
    lines = text.splitlines(keepends=True)
    out = []
    depth, ml = 0, None                         # [ { nesting inside a value; the open multi-line string's quotes
    for ln in lines:
        top = depth == 0 and ml is None
        comment = None
        i, n = 0, len(ln)
        if top and ln.lstrip().startswith("["):  # a [table] or [[array]] header: one line
            j = ln.find("#", ln.rfind("]") + 1) if "]" in ln else -1
            out.append((True, j if j >= 0 else None))
            continue
        while i < n:
            if ml is not None:
                k = ln.find(ml, i)
                while ml == '"""' and k > 0 and (k - len(ln[:k].rstrip("\\"))) % 2:   # \""" is escaped
                    k = ln.find(ml, k + 1)
                if k < 0:
                    break
                i = k + 3
                while i < n and ln[i] == ml[0]:  # """a"""" ends at the last three quotes
                    i += 1
                ml = None
                continue
            c = ln[i]
            if c == "#":
                comment = i
                break
            if c in "\"'":
                q3 = ln[i:i + 3]
                if q3 in ('"""', "'''"):
                    ml, i = q3, i + 3
                    continue
                j = i + 1
                while j < n and ln[j] != c and ln[j] not in "\r\n":
                    j += 2 if c == '"' and ln[j] == "\\" else 1
                i = j + 1
                continue
            if c in "[{":
                depth += 1
            elif c in "]}":
                depth = max(0, depth - 1)
            i += 1
        out.append((top, comment))
    return lines, out


_HEADER = re.compile(r"""^[ \t]*\[[ \t]*mcp_servers[ \t]*\.[ \t]*(?:ecadlib|"ecadlib"|'ecadlib')[ \t]*\][ \t]*(?:#.*)?$""")
_KEY = re.compile(r"""^[ \t]*(?:"([A-Za-z0-9_-]+)"|'([A-Za-z0-9_-]+)'|([A-Za-z0-9_-]+))[ \t]*=""")


def _without_ecadlib(data):
    d = json.loads(json.dumps(data, default=str))       # a deep copy (dates as text: compared the same way both sides)
    servers = d.get("mcp_servers")
    if isinstance(servers, dict):
        servers.pop(NAME, None)
        if not servers:
            d.pop("mcp_servers")
    return d


def merge_codex(text, cmd):
    """config.toml with [mcp_servers.ecadlib] running cmd -> (new text, the table as shown). Only command and args
    are set (and startup_timeout_sec / tool_timeout_sec when missing); every other line stays byte for byte, comments
    included. The new text is read back and must mean the old settings plus this entry, or nothing is written."""
    T = _toml()
    text = text or ""
    try:
        old = T.loads(text)
    except Exception as e:                              # tomllib.TOMLDecodeError
        raise ValueError(f"config.toml is not valid TOML ({e}), so ecadlib leaves it alone: fix it, or add the "
                         "entry by hand (docs/mcp.md shows it)") from None
    want = {"command": cmd[0], "args": list(cmd[1:])}
    cur = (old.get("mcp_servers") or {}).get(NAME) if isinstance(old.get("mcp_servers"), dict) else None
    shown = "\n".join([f"[mcp_servers.{NAME}]"] + [f"{k} = {_toml_value(v)}" for k, v in want.items()]
                      + [f"{k} = {_toml_value((cur or {}).get(k, v))}" for k, v in CODEX_DEFAULTS.items()])
    if isinstance(cur, dict) and all(cur.get(k) == v for k, v in want.items()) and all(k in cur for k in CODEX_DEFAULTS):
        return text, shown
    nl = "\r\n" if "\r\n" in text else "\n"
    lines, info = _scan(text)
    heads = [i for i, (top, _) in enumerate(info) if top and lines[i].lstrip().startswith("[")]
    mine = [i for i in heads if _HEADER.match(lines[i].rstrip("\r\n"))]
    hand = ValueError(f"config.toml already names mcp_servers.{NAME} in a form ecadlib does not rewrite (an inline "
                      f"table or dotted keys): change it by hand to\n{shown}")
    if cur is not None and not mine:
        raise hand
    if not mine:                                        # a new table at the end
        add = (nl if text and not text.endswith(("\n", "\r")) else "") + (nl if text.strip() else "")
        add += f"# ecadlib's MCP server (added by the ecadlib setup page){nl}" + nl.join(shown.split("\n")) + nl
        new = text + add
    else:
        h = mine[0]
        end = next((i for i in heads if i > h), len(lines))
        stmts = []                                      # (key, first line, last line) of each key in the table
        for i in range(h + 1, end):
            if not info[i][0]:
                continue
            m = _KEY.match(lines[i])
            if not m:
                continue
            j = i
            while j + 1 < end and not info[j + 1][0]:
                j += 1
            stmts.append((next(g for g in m.groups() if g), i, j))
        done, out, pos = set(), [], h + 1
        out.extend(lines[:h + 1])
        for key, i, j in stmts:
            out.extend(lines[pos:i])
            if key in want and key not in done:
                c = info[j][1]
                tail = "  " + lines[j][c:].rstrip("\r\n") if c is not None else ""
                out.append(f"{key} = {_toml_value(want[key])}{tail}{nl}")
                done.add(key)
            else:
                out.extend(lines[i:j + 1])
            pos = j + 1
        last = stmts[-1][2] + 1 if stmts else h + 1
        out.extend(lines[pos:last])
        missing = [f"{k} = {_toml_value(v)}{nl}" for k, v in want.items() if k not in done]
        missing += [f"{k} = {_toml_value(v)}{nl}" for k, v in CODEX_DEFAULTS.items()
                    if not (isinstance(cur, dict) and k in cur)]
        if out and not out[-1].endswith(("\n", "\r")):
            out[-1] += nl
        out.extend(missing)
        out.extend(lines[last:])
        new = "".join(out)
    try:
        got = T.loads(new)
    except Exception:
        raise hand from None
    mine_now = (got.get("mcp_servers") or {}).get(NAME) or {}
    if _without_ecadlib(got) != _without_ecadlib(old) or any(mine_now.get(k) != v for k, v in want.items()) \
            or any(k not in mine_now for k in CODEX_DEFAULTS) \
            or any(mine_now.get(k) != v for k, v in (cur or {}).items() if k not in want):
        raise hand
    return new, shown


# ------------------------------------------------------------------ Claude Code: its own command
def _claude_code_entry(environ=None):
    """The user-scope ecadlib entry Claude Code has now ({} when none, None when its file cannot be read)."""
    try:
        text, _, _ = _read(claude_code_config(environ))
        data = json.loads(text) if text else {}
    except (OSError, ValueError):
        return None
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    e = servers.get(NAME) if isinstance(servers, dict) else None
    return e if isinstance(e, dict) else {}


_CMD_META = set('&|<>^%"!()')                     # what cmd.exe reads in a .cmd shim's arguments


# ------------------------------------------------------------------ preview and apply
def _digest(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:32]


def _plan(client, ws_root):
    """(what the page shows, what apply does)."""
    if client not in CLIENTS:
        raise ValueError(f"client must be one of {', '.join(CLIENTS)}")
    cmd = server_command(ws_root)
    label = LABELS[client]
    res = {"client": client, "label": label, "command": cmd, "command_text": _cmdline(cmd), "backup": None,
           "can_write": True, "why": "", "changed": True}
    if client == "claude_code":
        cli = PP.find("claude")               # PATH only: the page may run in someone else's project folder
        cur = _claude_code_entry()
        same = bool(cur) and cur.get("command") == cmd[0] and list(cur.get("args") or []) == cmd[1:]
        add = ["claude", "mcp", "add", "--scope", "user", NAME, "--"] + cmd
        runs = [] if same else ([["claude", "mcp", "remove", "--scope", "user", NAME]] if cur else []) + [add]
        conf = claude_code_config()
        res.update(path=str(conf), found=bool(cli), changed=not same, runs=[_cmdline(r) for r in runs],
                   snippet=_cmdline(add), keeps="your other Claude Code servers and settings stay as they are",
                   steps=["In a terminal: claude mcp list shows ecadlib ... Connected",
                          "Start a new Claude Code session: ecadlib's tools are there"])
        if not cli:
            res.update(can_write=False, why="the claude command is not on this computer's PATH: paste the command "
                                            "below into a terminal where Claude Code runs")
        elif Path(cli).suffix.lower() in (".cmd", ".bat") and any(set(w) & _CMD_META for w in cmd):
            res.update(can_write=False, why="a folder name has a character Windows' claude.cmd cannot pass on "
                                            "safely: paste the command below into a terminal yourself")
        if res["changed"] and conf.is_file() and res["can_write"]:
            res["backup"] = str(conf.with_name(conf.name + ".ecadlib-bak"))
        res["digest"] = _digest(client, cmd, runs, cur)
        return res, {"kind": "run", "cli": cli, "runs": runs, "conf": conf}
    path = desktop_config() if client == "claude_desktop" else codex_config()
    text, bom, raw = _read(path)
    if client == "claude_desktop":
        found = path.parent.is_dir()
        new, entry = merge_desktop(text, cmd)
        others = len([k for k in ((json.loads(text) if text and text.strip() else {}).get("mcpServers") or {})
                      if k != NAME])
        snippet = json.dumps({"mcpServers": {NAME: entry}}, indent=2, ensure_ascii=False)
        keeps = (f"your {others} other server{'s' if others != 1 else ''} and other settings stay as they are"
                 if others else "your other settings stay as they are")
        steps = ["Quit Claude Desktop completely (not just its window) and start it again",
                 "In a new chat, ecadlib's tools are listed under the tools button"]
        missing = "Claude Desktop's settings folder was not found: install Claude Desktop, open it once, then " \
                  "press this again (or install the ecadlib .mcpb extension)"
    else:
        found = path.parent.is_dir() or bool(shutil.which("codex"))
        new, snippet = merge_codex(text, cmd)
        keeps = "your other settings, tables and comments stay as they are"
        steps = ["Start Codex again: /mcp lists ecadlib",
                 "For the free datasheet reads, see docs/mcp.md (Codex shortens long tool results)"]
        missing = "Codex was not found (no ~/.codex folder and no codex command): install Codex first, then press " \
                  "this again"
    res.update(path=str(path), found=found, exists=text is not None, changed=new != (text or ""), snippet=snippet,
               keeps=keeps, steps=steps)
    if not found:
        res.update(can_write=False, why=missing)
    if res["changed"] and text is not None:
        res["backup"] = str(path.with_name(path.name + ".ecadlib-bak"))
    res["digest"] = _digest(client, str(path), hashlib.sha256(raw or b"").hexdigest(), new)
    return res, {"kind": "file", "path": path, "text": (bom + new) if new else new, "existed": text is not None}


def preview(client, ws_root):
    """What Add to <client> would do. Writes nothing."""
    res, _ = _plan(client, ws_root)
    if not res["changed"]:
        res["message"] = f"ecadlib is already added to {res['label']} with these settings: nothing to change"
    return res


def apply(client, ws_root, digest):
    """Make the change the person saw in preview(); refused when anything differs from that preview (the file
    changed meanwhile, another workspace) or when it cannot be written. The old file is kept first."""
    res, act = _plan(client, ws_root)
    if not isinstance(digest, str) or digest != res["digest"]:
        raise ValueError(f"what would be written to {res['label']} is not what the preview showed (the file or the "
                         "workspace changed since): look at the new preview and press Write it again")
    if not res["can_write"]:
        raise ValueError(res["why"])
    if not res["changed"]:
        return dict(res, written=False, message=f"ecadlib is already added to {res['label']}: nothing changed")
    from .fsutil import write_text_atomic
    from .kicad_install import _backup
    if act["kind"] == "file":
        p = act["path"].resolve()              # (a link into a dotfiles folder stays one: the file it points to changes)
        if act["existed"] and not p.stat().st_mode & 0o200:
            raise ValueError(f"not written: {p} is read-only. Make it writable, then add ecadlib again")
        mode = None
        if act["existed"]:
            res["backup"] = str(_backup(p))
            mode = p.stat().st_mode & 0o777
        p.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(p, act["text"])
        if mode is not None and os.name != "nt":
            os.chmod(p, mode)
        return dict(res, written=True, message=f"ecadlib added to {res['label']} in {p}")
    conf = act["conf"]
    if conf.is_file():
        res["backup"] = str(_backup(conf))
    out = []
    for r in act["runs"]:
        try:
            p = subprocess.run([act["cli"]] + r[1:], capture_output=True, text=True, timeout=120,
                               stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ValueError(f"could not run {r[0]} ({type(e).__name__}): paste the command into a terminal "
                             "yourself") from None
        said = ((p.stdout or "") + (p.stderr or "")).strip()
        if p.returncode != 0:
            raise ValueError(f"`{_cmdline(r[:5])} ...` failed ({p.returncode}): {said[-500:]}")
        out.append(said[-300:])
    return dict(res, written=True, output=out, message="ecadlib added to Claude Code (user scope)")
