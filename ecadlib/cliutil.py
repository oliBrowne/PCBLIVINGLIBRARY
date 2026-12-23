"""Quality-of-life plumbing for the `ecadlib` command line (used by ecadlib/cli.py):

- environment defaults: ECADLIB_LIB (one or more KiCad library folders, separated by the OS path separator, ':' on
  Linux/macOS, ';' on Windows) and ECADLIB_WORKSPACE (workspace folder) fill in --lib / --workspace for the commands
  that take them when the flag is not given. A flag on the command line always wins. ECADLIB_CONFIG (the rules file)
  is handled by ecadlib.rules.find, so every command that searches for ecadlib.toml uses it.
- friendly errors: an expected error (missing file, bad JSON, bad table, missing package, no permission) becomes one
  line with a hint instead of a traceback; --debug or ECADLIB_DEBUG=1 shows the traceback."""
import json, os

# env var -> (flag, {command: None (any) | (subcommands the flag belongs to, added at the end of argv)}).
# Only commands where the flag means the same thing: --workspace is a folder here (a365 / upkeep / lifecycle /
# upstream use --workspace for an Altium 365 URL, so they are not listed).
ENV_FLAGS = {
    "ECADLIB_LIB": ("--lib", {"triage": None, "librarian": None, "resolve": None, "kicad-export": None, "mcp": None,
                              "ui": None, "doctor": None}),
    "ECADLIB_WORKSPACE": ("--workspace", {"ui": None, "visual-check": None, "doctor": None, "status": None,
                                          "review": None}),
}
# (`ecadlib mcp` reads ECADLIB_WORKSPACE itself, to say where its workspace came from: firstrun.mcp_workspace)
DEBUG_ENV = "ECADLIB_DEBUG"


def _has_flag(argv, flag):
    for a in argv:
        if a == "--":
            return False
        if a == flag or a.startswith(flag + "="):
            return True
    return False


def _subcommand(argv):
    """The first positional word: the subcommand. Options before it (agent's --workspace / --rules) take a value."""
    it = iter(argv)
    for a in it:
        if a == "--":
            return None
        if a.startswith("-"):
            if "=" not in a:
                next(it, None)
            continue
        return a
    return None


def env_defaults(cmd, argv, environ=None):
    """argv (the command's own arguments) with --lib / --workspace added from the environment where the command takes
    them and the user did not give them. Returns (new argv, [notes]) - notes name what was added (for --debug)."""
    environ = os.environ if environ is None else environ
    argv, notes = list(argv), []
    if any(a in ("-h", "--help") for a in argv):
        return argv, notes
    for var, (flag, cmds) in ENV_FLAGS.items():
        val = (environ.get(var) or "").strip()
        if not val or cmd not in cmds or _has_flag(argv, flag):
            continue
        values = [v for v in val.split(os.pathsep) if v.strip()] if flag == "--lib" else [val]
        extra = [x for v in values for x in (flag, v.strip())]
        subs = cmds[cmd]
        if subs is None:
            argv = extra + argv                       # top-level option: before any subcommand
        elif _subcommand(argv) in subs:
            argv = argv + extra                       # a subcommand's option: after it
        else:
            continue
        notes.append(f"{flag} from ${var}")
    return argv, notes


def debug_wanted(argv, environ=None):
    """(debug?, argv without --debug). --debug may go anywhere before a bare '--'."""
    environ = os.environ if environ is None else environ
    out, debug, rest = [], False, False
    for a in argv:
        if a == "--":
            rest = True
        if a == "--debug" and not rest:
            debug = True
            continue
        out.append(a)
    return debug or (environ.get(DEBUG_ENV, "").strip().lower() not in ("", "0", "false", "no", "off")), out


def bad_json(e, path=None):
    """(message, hint) for a JSON file json.loads refused: the file, where it breaks, what to do. path: the file, when the
    caller knows it; the error knows only the text, so else a file named on this command line that holds that text."""
    import sys
    from pathlib import Path
    for f in () if path else (p for w in sys.argv[1:] for p in (Path(w), Path(w) / "plan.json")):
        try:
            if f.suffix.lower() == ".json" and f.read_text(encoding="utf-8-sig") == e.doc.lstrip("\ufeff"):
                path = f
                break
        except (OSError, ValueError):
            pass
    hint = ("put back an earlier copy of it; if there is none, rename it and run `ecadlib librarian` into that folder again "
            "(approvals and choices recorded in it have to be made again)"
            if Path(path or "").name == "plan.json" else "is this the right file? plan.json is written by `ecadlib librarian`")
    return f"{f'{path}: ' if path else ''}not valid JSON: cut short or damaged at line {e.lineno} column {e.colno}", hint


def friendly(e):
    """(one-line message, hint, exit code) for an exception, or None when it is not one we expected (a bug)."""
    import re
    from pathlib import Path
    name = getattr(e, "filename", None)
    held = False
    if name and getattr(e, "filename2", None):      # os.replace(temp, target) of fsutil's crash-safe writes: the
        from .fsutil import atomic_tmp              # target is the file the person knows (and has open in Altium)
        if atomic_tmp(name):
            name, held = e.filename2, True
    if getattr(type(e), "plain_error", False):    # change control / ledger refusals: their own words and hint
        return (str(e), getattr(e, "hint", "") or "see the docs", 2)
    web = re.match(r"(https?|ftp):[/\\]+(.+)", str(name or ""), re.I) if isinstance(e, OSError) else None
    if web:                                       # (Path turned https:// into https:/, on Windows https:\)
        return (f"{web[1]}://{web[2]} is a web address, not a file on this computer".replace("\\", "/"),
                "download the file first, then give its path", 2)
    if isinstance(e, FileNotFoundError):
        return (f"file not found: {name or e}", f"check the path (relative paths start at {os.getcwd()})", 2)
    if isinstance(e, PermissionError):
        if held or os.name == "nt":                 # Windows refuses to replace a file another program has open
            return (f"permission denied: {name or e}", "close the file where it is open (Altium, KiCad, Excel, an "
                    "editor) and run again; else check its permissions or pick another output folder", 2)
        return (f"permission denied: {name or e}", "check the file's owner and permissions, or pick another output folder", 2)
    if isinstance(e, IsADirectoryError):
        plan = Path(name or "") / "plan.json"
        return (f"expected a file but got a folder: {name or e}", f"give the plan inside it: {shell_word(plan)}"
                if name and plan.is_file() else "name the file inside that folder", 2)
    if isinstance(e, NotADirectoryError):
        return (f"expected a folder but got a file: {name or e}", "check the path", 2)
    if isinstance(e, json.JSONDecodeError):
        return (*bad_json(e), 2)
    if isinstance(e, UnicodeDecodeError):
        return (f"file is not readable text ({e.encoding}: {e.reason})", "save the file as UTF-8 (CSV UTF-8 in Excel)", 2)
    if isinstance(e, ModuleNotFoundError) and e.name and not e.name.startswith("ecadlib"):
        pkg = {"PIL": "pillow", "yaml": "pyyaml"}.get(e.name.split(".")[0], e.name.split(".")[0])
        return (f"missing Python package {e.name!r}", f"pip install {pkg}  (or run `ecadlib doctor`)", 2)
    if type(e).__module__.startswith("pandas") and type(e).__name__ in ("EmptyDataError", "ParserError"):
        return (f"cannot read the table: {e}", "a BOM needs a header row (CSV, TSV or XLSX)", 2)
    if isinstance(e, OSError):
        return (f"{e.strerror or e}" + (f": {name}" if name else ""), "check the path and the disk", 2)
    return None


def plain(e):
    """An error's words for a message line: friendly()'s plain words for a file error ("file not found: x.csv"),
    never a raw "[Errno 2] No such file or directory: 'x.csv'"; else the error's own text."""
    f = friendly(e) if isinstance(e, OSError) and (e.filename or e.errno) else None   # one raised with our own words:
    return f[0] if f else str(e)                                                   # those, as they are


def refuse(cmd, e, hint, out=None):
    """For a command that catches its own errors: friendly()'s line and hint when it knows the error, else the
    error's own words with `hint`; exit 2. A FileNotFoundError without a file name already says which path."""
    import sys
    f = None if isinstance(e, FileNotFoundError) and not e.filename else friendly(e)
    msg, why = (f[0], f[1]) if f else (str(e), hint)
    print(f"ecadlib {cmd}: {msg}\n  hint: {why}", file=out or sys.stderr)
    return 2


def report(cmd, e, out):
    """Print one line (and a hint) for e to `out`; returns the exit code."""
    f = friendly(e)
    if f is None:                                   # a bug: saved on this computer for `ecadlib report-bug`
        from . import bugreport
        bugreport.record(cmd, e)
        msg, hint, code = (f"internal error ({type(e).__name__}: {e})",
                           "this looks like a bug in ecadlib: `ecadlib report-bug` shows what was saved and opens a "
                           f"GitHub issue you check before sending (--debug or {DEBUG_ENV}=1 shows the traceback)", 1)
    else:
        msg, hint, code = f[0], f[1] + "; --debug shows the traceback", f[2]
    print(f"ecadlib {cmd}: {msg}\n  hint: {hint}", file=out)
    return code


class _Watch:
    """A stream wrapper that passes everything on and remembers what went through it (stdout: whether anything did;
    stderr: the text, its last 20000 characters)."""

    def __init__(self, stream, keep=False):
        self.stream, self.keep, self.n, self.text = stream, keep, 0, ""

    def write(self, s):
        self.n += len(s)
        if self.keep:
            self.text = (self.text + s)[-20000:]
        return self.stream.write(s)

    def __getattr__(self, name):
        return getattr(self.stream, name)


def json_error(cmd, code, err_text):
    """The error object a failing `--json` run prints: {ok: false, command, exit_code, error, hint}. error is the first
    message line on stderr without its `ecadlib <cmd>:` / `error:` prefix; hint the `hint:` line after it."""
    import re
    lines = [ln.rstrip() for ln in str(err_text or "").splitlines() if ln.strip()]
    msg = hint = None
    usage = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("usage:"):
            usage = True
            continue
        if s.startswith("hint:"):
            hint = hint or s[len("hint:"):].strip()
            continue
        if usage and ln.startswith(" ") or s.startswith("warning:"):
            continue
        if msg is None:
            msg = re.sub(r"^(?:ecadlib(?: [\w-]+){0,3}: (?:error: )?|error: )", "", s)
    return {"ok": False, "command": cmd, "exit_code": code, "error": msg or f"failed (exit code {code})", "hint": hint}


def json_errors(cmd, fn):
    """Run fn() (a command run with --json) and, when it fails without printing anything on stdout (a missing file,
    an option the command does not take), print json_error() there, so a script reading the JSON always gets JSON.
    The words on stderr stay as they are. Returns fn()'s exit code; SystemExit (argparse) is raised again after."""
    import sys
    out, err = _Watch(sys.stdout), _Watch(sys.stderr, keep=True)
    sys.stdout, sys.stderr = out, err
    code = None
    try:
        code = fn()
        return code
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 0 if e.code is None else 1
        if isinstance(e.code, str):                   # sys.exit("message"): Python prints it after we return
            err.text += e.code + "\n"
        raise
    finally:
        sys.stdout, sys.stderr = out.stream, err.stream
        if isinstance(code, int) and not isinstance(code, bool) and code != 0 and not out.n:
            try:
                print(json.dumps(json_error(cmd, code, err.text)), file=sys.stdout)
            except OSError:                           # the reader went away
                pass


def shell_word(s, nt=None):
    """A path as one shell word for a printed command (a "next:" hint): as it is when it needs no quoting, else quoted
    for the shell it will be pasted into (cmd.exe / PowerShell on Windows, sh elsewhere). Windows: in double quotes
    whenever anything but plain characters is in it (subprocess.list2cmdline quotes only blanks, so R&D or (LF) stayed
    bare and cmd.exe split the line at the &), trailing backslashes doubled so the closing quote is not escaped."""
    import re, shlex, subprocess
    s = str(s)
    if re.fullmatch(r"[\w@%+=:,./\\-]+", s):
        return s
    if not (os.name == "nt" if nt is None else nt):
        return shlex.quote(s)
    if '"' in s:                               # never in a Windows file name; a part name: the C runtime's rules
        return subprocess.list2cmdline([s])
    tail = re.search(r"\\*$", s).group(0)
    return f'"{s}{tail}"'


def part_cmd(verb, plan, part):
    """`ecadlib part VERB` for one part as a hint prints it: plan and part each one shell word, and a part name that
    starts with "-" written so that it is not read as an option."""
    dash, word = str(part).startswith("-"), shell_word(part)
    if verb in ("approve", "reject"):
        return f"ecadlib part {verb} {shell_word(plan)} --part{'=' if dash else ' '}{word}"
    return f"ecadlib part {verb} {'-- ' if dash else ''}{shell_word(plan)} {word}"
