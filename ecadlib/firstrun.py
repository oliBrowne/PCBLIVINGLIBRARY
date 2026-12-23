"""First-run conveniences for a new user (used by `ecadlib init`, `ecadlib demo` and ecadlib/cli.py):

- setup questions for `ecadlib init`: which tool (Altium / KiCad / both), your library folders, the workspace folder,
  which part sources to use, and which API keys are set (variable NAMES only, never values). The answers go in
  ecadlib.toml [setup] (and [sources] order); `--yes` takes the defaults without asking. Afterwards `init` runs the
  doctor and prints the next commands to run.
- `ecadlib demo`: a small library built from a bundled sample BOM, fully offline (standard parts only, no keys), in a
  real workspace folder, so `ecadlib status` and `ecadlib ui` can open it.
- checks the CLI runs before a command: --lib folders that do not exist and output folders that cannot be written
  give one line and a fix instead of a traceback or a silent empty result; [setup] libs / workspace fill in --lib /
  --workspace when neither the command line nor ECADLIB_LIB / ECADLIB_WORKSPACE give them.
- `blockers(rows)`: after a librarian run, one line per thing that held parts back for a reason outside the part
  (network blocked, no API key for the datasheet reader), with the fix."""
import argparse, json, os, re, shutil, sys, tempfile, time
from pathlib import Path

from . import rules as RU
from . import userconfig as UC
from .cliutil import shell_word
from .migrate import guard_links

TOOLS = ("altium", "kicad", "both")
DEMO_BOM = Path(__file__).with_name("assets") / "demo_bom.csv"
DEMO_NAME = "ecadlib_demo"
DEMO_HEADER = "# ecadlib demo workspace (written by `ecadlib demo`)"


# ------------------------------------------------------------------ setup questions (ecadlib init)
def key_status(rules=None, environ=None):
    """[(env var name, set?, what it unlocks)] - names only; values are never read beyond 'is it non-empty'."""
    from .doctor import key_services
    environ = os.environ if environ is None else environ
    out = []
    for name, env, why in key_services(rules):
        ok = all(UC.secret(e, environ) for e in env)   # Altium 365: NEXAR_TOKEN / the sign-in, not a stored app
        out.append((" + ".join(env), ok, why))
    return out


def reader_key(rules=None, environ=None, keys=None):
    """-> (what the datasheet reader's model needs, ready?) for the configured [ai] / [datasheet] model: a Claude key
    variable, another provider's key variable, or none at all (a local server such as Ollama)."""
    from . import llm as LL
    environ = os.environ if environ is None else environ
    try:
        ep = LL.endpoint(rules if isinstance(rules, dict) else None, "datasheet")
    except LL.AIConfigError as e:
        return f"[ai] needs fixing first: {e}", False
    if ep.get("preset") == "bedrock":
        ok = bool(LL.key_for(ep, environ=environ))
        return ("needs an AWS region and AWS credentials, which are " + ("set" if ok else "not set yet")), ok
    if ep["provider"] == "anthropic":
        from .doctor import _ai_key_env
        env = _ai_key_env(rules)
        ok = next((ok for n, ok, _ in (keys if keys is not None else key_status(rules, environ)) if n == env), False)
        return f"needs {env}, which is {'set' if ok else 'not set yet'}", ok
    k = LL.key_for(ep, environ=environ)
    if k == LL.NO_KEY:
        return f"{ep['model']} at {ep['base_url']}: no key needed", True
    return f"needs {ep['key_env']}, which is {'set' if k else 'not set yet'}", bool(k)


def reads_off(rules, paid=True):
    """Why no datasheet is read in this workspace and where to switch that on, or "": said wherever a read is asked for.
    [sources] order without datasheet switches off the free reads too; the setup's "no AI" wrote that until 2026-12
    (audit 2026-12-21, U4), and the file is never changed unasked. paid: [ai] paid_reads = false counts as well."""
    if not isinstance(rules, dict):
        return ""
    if "datasheet" not in ((rules.get("sources") or {}).get("order") or ["datasheet"]):
        return (f"datasheet reads are switched off, the free ones too: [sources] order in {rules.get('_file') or 'ecadlib.toml'} "
                "has no \"datasheet\" (an older ecadlib wrote that for \"no AI\"). To switch them on, add \"datasheet\" to that "
                "list, or pick an AI model on the setup page (`ecadlib setup`)")
    from . import llm as LL
    return LL.PAID_OFF if paid and LL.paid_off(rules) else ""


def _split(text):
    return [p.strip() for p in re.split(r"[,;]", text or "") if p.strip()]


def _yes(ans, default=True):
    ans = (ans or "").strip().lower()
    return default if not ans else ans in ("y", "yes", "1", "true")


def ask_setup(existing=None, given=None, inp=input, out=print, interactive=True, rules=None, environ=None):
    """The [setup] answers {tool, libs, workspace, sources, unofficial}. existing: the current [setup]/[sources]/
    [providers] of ecadlib.toml (its values are the defaults); given: values from the command line (never asked).
    interactive=False: no questions, defaults only. sources is the [sources] order to write, or None to leave it as it
    is; unofficial is the [providers] unofficial answer (EasyEDA / JLCPCB search, on unless the person says no), or
    None when not asked."""
    existing, given = existing or {}, {k: v for k, v in (given or {}).items() if v not in (None, [], "")}
    st = dict(existing.get("setup") or {})
    cur_sources = list((existing.get("sources") or {}).get("order") or RU.DEFAULTS["sources"]["order"])
    ans = {"tool": given.get("tool") or st.get("tool") or "both",
           "libs": list(given.get("libs") or st.get("libs") or []),
           "workspace": given.get("workspace") or st.get("workspace") or "ecadlib_workspace",
           "sources": list(given["sources"]) if given.get("sources") else None,
           "unofficial": given.get("unofficial"), "paid_reads": None}
    keys = key_status(rules, environ)
    ds_need, ds_key = reader_key(rules, environ, keys)
    if interactive:
        out("\nSetup (Enter keeps the value in [brackets]):")
        if "tool" not in given:
            for _ in range(3):
                a = inp(f"  Which tool do you make libraries for? altium / kicad / both [{ans['tool']}]: ").strip().lower()
                if not a or a in TOOLS:
                    ans["tool"] = a or ans["tool"]
                    break
                out("    please type altium, kicad or both")
            else:
                out(f"    keeping {ans['tool']}")
        if "libs" not in given:
            a = inp("  Your existing library folders (KiCad .kicad_sym/.pretty or Altium .SchLib/.PcbLib), separated by commas"
                    f" [{', '.join(ans['libs']) or 'none'}]: ").strip()
            if a:
                ans["libs"] = [] if a.lower() == "none" else _split(a)
            for l in ans["libs"]:
                if not Path(l).expanduser().exists():
                    out(f"    note: {l} does not exist yet; check the path (the setup check will flag it too)")
        if "workspace" not in given:
            a = inp(f"  Folder where ecadlib keeps your BOMs and the libraries it builds [{ans['workspace']}]: ").strip()
            ans["workspace"] = a or ans["workspace"]
        if ans["sources"] is None:
            online = _yes(inp("  Look missing parts up online (KiCad library on gitlab.com)? [Y/n]: "))
            if online and "unofficial" not in given:
                was = bool((existing.get("providers") or {}).get("unofficial", RU.DEFAULTS["providers"]["unofficial"]))
                ans["unofficial"] = _yes(inp("  Also use EasyEDA/LCSC parts? They come from undocumented endpoints, not an "
                                             f"official API; review them before use [{'Y/n' if was else 'y/N'}]: "), default=was)
            was_off = (existing.get("ai") or {}).get("paid_reads") is False or not existing.get("ai") and RU.page_says_no_ai()
            ds_key = ds_key and not was_off
            ds = _yes(inp(f"  Let a model read datasheets: for parts no library has, and to compare "
                          f"footprints from KiCad's library or the standard packages with the maker's drawing? ({ds_need}) "
                          f"[{'Y/n' if ds_key else 'y/N'}]: "), default=ds_key)
            ans["paid_reads"] = ds if was_off or not ds else None    # a "no" is a setting of its own: datasheet stays in
            want = lambda s: online or s not in ("kicad", "easyeda") + (() if ds else ("datasheet",))   # the order, for
            order = [s for s in cur_sources if want(s)]                                              # the free reads
            for i, s in enumerate(RU.DEFAULTS["sources"]["order"]):   # a yes brings back a source an earlier no dropped,
                if s not in order and want(s) and (s != "easyeda" or ans["unofficial"]) and (s != "datasheet" or ds):   # at its place
                    before = RU.DEFAULTS["sources"]["order"][:i]
                    order.insert(max([order.index(x) + 1 for x in before if x in order], default=0), s)
            if "standard" not in order:
                order.append("standard")
            ans["sources"] = order if order != cur_sources else None
            if not ds:
                out("    nothing paid will be started ([ai] paid_reads = false). " + (
                    "Free: `ecadlib librarian BOM --read-with-assistant` hands each datasheet to an AI assistant you "
                    "already use" if "datasheet" in order else "Note: " + reads_off({"sources": {"order": order}})))
    return ans


def setup_raw(ans):
    """The rules-file sections for the answers (added to what `init` infers)."""
    raw = {"setup": {"tool": ans["tool"], "libs": [str(l) for l in ans["libs"]], "workspace": str(ans["workspace"])}}
    if ans.get("sources"):
        raw["sources"] = {"order": list(ans["sources"])}
    if ans.get("unofficial") is not None:
        raw["providers"] = {"unofficial": bool(ans["unofficial"])}
    if ans.get("paid_reads") is not None:
        raw["ai"] = {"paid_reads": bool(ans["paid_reads"])}
    return raw


def keys_lines(rules=None, environ=None):
    """One line on the API keys that matter for a first run (names only); the doctor lists every one."""
    main = [k for k in key_status(rules, environ) if not k[2].endswith("part lookups")]
    have = [n for n, ok, _ in main if ok]
    miss = [f"{n} ({why.split(',')[0]})" for n, ok, why in main if not ok]
    return ["API keys (names only; `ecadlib keys set NAME`, the setup page or your environment, never ecadlib.toml): "
            + "; ".join(x for x in (f"set: {', '.join(have)}" if have else "", f"not set: {', '.join(miss)}" if miss else "") if x)
            + ". None is needed for KiCad-library and standard parts."]


def next_steps(ans, rules_file="ecadlib.toml"):
    """[(command, what it does)]: the 2-3 commands to run after `ecadlib init`."""
    from .cliutil import shell_word as q             # a folder with a space stays one word when pasted
    ws = ans.get("workspace") or "ecadlib_workspace"
    lib = f"{ws}/librarian/YOUR_BOM"                 # <workspace>/librarian/*/plan.json: `ecadlib status` lists it
    steps = [("ecadlib demo", "see a real result first: a small library from a bundled BOM, offline, in under a minute"),
             (f"ecadlib librarian YOUR_BOM.csv -o {q(lib)}", "fill every missing symbol and footprint for your BOM, then the "
                                                             "release check (`ecadlib status` shows the result)")]
    if ans.get("tool") in ("kicad", "both"):
        steps.append((f"ecadlib kicad-export {q(lib + '/plan.json')} -o {q(f'{ws}/kicad/YOUR_BOM')} --name YOUR_BOM",
                      "the library as KiCad files with fp-lib-table / sym-lib-table; add --install (KiCad closed) "
                      "to put it into KiCad itself, so every project sees it"))
    if ans.get("tool") in ("altium", "both"):
        steps.append(("ecadlib ui", f"or do it in the web UI on {ws}: drop your BOM there, review held parts, sign off, send "
                                    "to Altium (DbLib, .SchLib/.PcbLib, Altium 365); a plan made on the command line is "
                                    f"reviewed with `ecadlib review {q(lib + '/plan.json')}`"))
    return steps


def finish_init(ans, rules_file, out=print, environ=None, run_doctor=True):
    """After `init` wrote the file: make the workspace folder, run the doctor, print the next commands. Returns the
    doctor report (None when not run)."""
    from . import doctor
    ws = Path(ans["workspace"]).expanduser()
    if not ws.is_absolute():
        ws = Path(rules_file).resolve().parent / ws
    try:
        ws.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        out(f"could not create the workspace {ws}: {e.strerror or e}")
    rules = RU.load(str(rules_file))
    for line in keys_lines(rules, environ):
        out(line)
    rep = None
    if run_doctor:
        libs = [str(_rel_to(l, rules_file)) for l in ans["libs"]]
        rep = doctor.run(str(ws), libs, str(rules_file), environ)
        out("\nChecking the setup (ecadlib doctor):")
        from . import term as TM               # styled on a terminal; plain when captured (web UI, tests)
        out(doctor.render(rep, TM.wants_style(sys.stdout), TM.term_width(sys.stdout), TM.VERBOSITY) if out is print
            else doctor.render(rep))
    out("\nNext:")
    for c, why in next_steps(ans):
        out(f"  {c}\n      {why}")
    return rep


def setup_workspace(start="."):
    """The [setup] workspace of the ecadlib.toml found from `start` (relative paths start at that file), or None."""
    try:
        f = RU.find(start)
        ws = (RU.parse_text(RU.read_file(f), f.name).get("setup") or {}).get("workspace") if f else None
    except Exception:
        return None
    if not isinstance(ws, str) or not ws.strip():
        return None
    p = _rel_to(ws, f)
    try:
        return Path(os.path.relpath(p, Path.cwd().resolve()))   # short on the screen when below the current folder
    except ValueError:                        # another drive on Windows
        return p


def out_workspace(start=".", environ=None):
    """The workspace `ecadlib status` and `ecadlib ui` read when no --workspace is given, for output to land in:
    $ECADLIB_WORKSPACE, else [setup] workspace, else ./ecadlib_workspace when it exists, else the folder picked on
    the setup page (settings.json) when it exists; else None."""
    environ = os.environ if environ is None else environ
    env = (environ.get("ECADLIB_WORKSPACE") or "").strip()
    if env:
        return Path(env).expanduser()
    ws = setup_workspace(start)
    if ws:
        return ws
    if (Path(start) / "ecadlib_workspace").is_dir():
        return Path(start) / "ecadlib_workspace"
    page = _settings_workspace(start, environ)
    return Path(page[0]) if page else None


def mcp_workspace(start=".", environ=None):
    """(folder, where it came from) for `ecadlib mcp` without --workspace: $ECADLIB_WORKSPACE, else [setup] workspace,
    else the folder picked on the setup page (settings.json: the one the desktop app and its page use, so what an
    assistant asks for waits on that page; test audit 2026-12-07), else ./ecadlib_workspace in the folder the
    assistant app started ecadlib in, as before. Unlike the other commands, ./ecadlib_workspace does not win over
    the setup page: an assistant app starts ecadlib in a folder of its own choosing."""
    environ = os.environ if environ is None else environ
    env = (environ.get("ECADLIB_WORKSPACE") or "").strip()
    if env:
        return Path(env).expanduser(), "$ECADLIB_WORKSPACE"
    ws = setup_workspace(start)
    if ws:
        return ws, "[setup] workspace in ecadlib.toml"
    try:
        page = UC.load_settings(environ).get("workspace")
    except Exception:
        page = None
    if isinstance(page, str) and page.strip():
        return Path(page).expanduser(), "the setup page (settings.json)"
    return Path(start) / "ecadlib_workspace", "./ecadlib_workspace in the folder the assistant app started in (no setup page yet)"


def bom_stem(bom):
    """A BOM's name as a folder / report name: punctuation -> '_', no trailing dot (Windows drops it, so 'rev2.' and
    'rev2' would be one folder there), no Windows device name (aux.csv, the auxiliary board's BOM -> 'aux_') and short
    enough to put words around."""
    from .fsutil import portable_stem, short_stem
    return portable_stem(short_stem(re.sub(r"[^\w.-]+", "_", Path(str(bom)).stem).rstrip(".") or "bom"))


def default_out(kind, bom, start=".", note=None):
    """Default -o of `librarian` / `triage` for this BOM: <workspace>/librarian/<BOM name> or
    <workspace>/reports/triage_<BOM name> in the workspace `ecadlib status` looks at (out_workspace), else
    out/librarian (out/librarian-<BOM name> once that holds another BOM's library: audit 2026-12-21, U10) / out/triage.
    note(text) is told when another BOM's plan has the folder and this BOM gets its own."""
    ws = out_workspace(start)
    guard_links(ws or Path(start) / "out")
    stem = bom_stem(bom)
    if kind == "librarian":
        places = [ws / "librarian" / stem] if ws else [Path("out/librarian"), Path(f"out/librarian-{stem}")]
        mine = _resolved(bom)
        if mine:                                  # another BOM with this file name (projA/bom.csv, projB/bom.csv)
            import hashlib
            places.append(places[-1].with_name(f"{places[-1].name}_{hashlib.sha1(os.fsencode(str(mine))).hexdigest()[:8]}"))
        held = [_plan_bom_path(d) for d in places]
        k = next((k for k, other in enumerate(held) if other and other == mine),      # this BOM's own, wherever it is;
                 next((k for k, other in enumerate(held) if not other or not mine or _same_bom(other, mine)),   # else the
                      len(places) - 1))                                               # first folder that is free
        if k and held[0] and note:                # never a silent replace
            from .approvals import policy_file
            rules = None if policy_file(places[k]) else policy_file(places[0])
            note(f"note: {places[0]} holds the plan for {held[0]}; this BOM's plan is in {places[k]}. Sign-offs and "
                 "releases anyway given there do not count here" + (f", and its sign-off rules do not apply here (copy "
                 f"{rules} to {places[k]} for the same rules)" if rules else "") + ". Is this the next revision of that "
                 f"board? Run again with -o {places[0]} to go on with its library.")
        return str(places[k]) if ws or k else "out/librarian"
    return str(ws / "reports" / f"triage_{stem}") if ws else "out/triage"


def _resolved(p):
    try:
        return Path(str(p)).expanduser().resolve()
    except (OSError, ValueError, RuntimeError):
        return None


def _same_bom(other, mine):
    """The plan folder's recorded BOM (other) is this BOM (mine): the same file however it is spelled (samefile: case
    on macOS, 8.3 names / subst on Windows, links), or the recorded one no longer exists (the project folder or the
    workspace was moved or renamed: the same plan moving on, not another BOM's)."""
    try:
        if not other.exists():
            return True
        if mine.exists():
            return os.path.samefile(other, mine)
    except OSError:
        pass
    return other == mine


def _plan_bom_path(out):
    """The BOM file whose plan is in folder `out` (its library.lock.json, the path relative to `out`), or None."""
    try:
        f = json.loads((Path(out) / "library.lock.json").read_text(encoding="utf-8"))["bom"]["file"]
        return _resolved(Path(out) / str(f)) if f else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def rules_start(out, given_out):
    """Where `librarian` / `triage` look for ecadlib.toml: from -o when the person gave one (as before); when -o was
    defaulted into the workspace (default_out), the current folder's file still wins, as it did when the default was
    ./out/..., and the workspace's own file is used only when there is none here."""
    if given_out:
        return out
    try:
        return "." if RU.find(".") else out
    except Exception:
        return out


def default_cache(start="."):
    """Default --cache of the commands that download: <workspace>/http_cache, the one the web UI, the MCP server and the
    menus use for that workspace (out_workspace), else out/http_cache. One cache per workspace: run from another folder,
    a command does not download the same datasheets again or pay again for datasheet answers it already has.
    A workspace folder that is not there (a stale setting, an unplugged drive) is not created for a cache: out/http_cache.
    An out/http_cache here that already holds downloads (a run before the workspace, a cache copied in for an offline
    replay) keeps being used until the workspace has its own: those answers are not paid for again."""
    try:
        ws = out_workspace(start)
    except Exception:                         # a broken settings file: the old default
        ws = None
    old = Path(start) / "out" / "http_cache"
    if not ws or not Path(ws).is_dir() or (old.is_dir() and not (Path(ws) / "http_cache").is_dir()):
        return "out/http_cache"
    return str(Path(ws) / "http_cache")


def _rel_to(p, rules_file):
    p = Path(str(p)).expanduser()
    return p if p.is_absolute() else (Path(rules_file).resolve().parent / p)


# ------------------------------------------------------------------ [setup] defaults for --lib / --workspace
def config_defaults(cmd, argv, environ=None, start="."):
    """argv with --lib / --workspace from ecadlib.toml [setup] added where the command takes them (the same commands
    as ECADLIB_LIB / ECADLIB_WORKSPACE) and neither the command line nor the environment gives them. Relative paths
    in [setup] start at the rules file's folder. Returns (argv, notes). Never raises: a bad file is left to the command."""
    from .cliutil import ENV_FLAGS, _has_flag, _subcommand
    environ = os.environ if environ is None else environ
    argv, notes = list(argv), []
    if any(a in ("-h", "--help") for a in argv):
        return argv, notes
    wanted = [(var, flag, cmds[cmd]) for var, (flag, cmds) in ENV_FLAGS.items()
              if cmd in cmds and not (environ.get(var) or "").strip() and not _has_flag(argv, flag)]
    if not wanted:
        return argv, notes
    try:
        f = RU.find(start)
        raw = RU.parse_text(RU.read_file(f), f.name) if f else {}
        st = raw.get("setup") or {}
    except Exception:
        f, st = None, {}
    for var, flag, subs in wanted:
        vals = st.get("libs") if flag == "--lib" else [st.get("workspace")] if st.get("workspace") else []
        vals = [v for v in (vals or []) if isinstance(v, str) and v.strip()]
        where = f"[setup] in {f}"
        if vals:
            vals = [str(_rel_to(v, f)) for v in vals]
        elif flag == "--workspace":
            vals, where = _settings_workspace(start, environ), "the setup page (settings.json)"
        elif "libs" not in st:                  # no [setup] libs here (none given: `libs = []` says none): the
            used = mcp_workspace(start, environ)[0] if cmd == "mcp" and not _has_flag(argv, "--workspace") else None
            vals, where = _settings_libs(start, environ, argv, used), "the setup page (settings.json)"   # page's folders
        if not vals:
            continue
        extra = [x for v in vals for x in (flag, v)]
        if subs is None:
            argv = extra + argv
        elif _subcommand(argv) in subs:
            argv = argv + extra
        else:
            continue
        notes.append(f"{flag} from {where}")
    return argv, notes


def _settings_workspace(start=".", environ=None):
    """[the workspace chosen on the setup page / desktop app] (settings.json), the last default for --workspace, when
    it is a folder and there is no ./ecadlib_workspace here (that one keeps winning, as before); else []."""
    try:
        w = UC.load_settings(environ).get("workspace")
        if isinstance(w, str) and w.strip() and Path(w).expanduser().is_dir() \
                and not (Path(start) / "ecadlib_workspace").exists():
            return [str(Path(w).expanduser())]
    except Exception:
        pass
    return []


def _settings_libs(start=".", environ=None, argv=(), used=None):
    """The library folders saved on the setup page (settings.json), when its workspace is the one in use here (a
    --workspace in argv, else out_workspace: $ECADLIB_WORKSPACE, [setup] workspace, ./ecadlib_workspace, the page's)
    and they are folders; else []."""
    page = _settings_workspace(start, environ)
    if not page:
        return []
    given = _values(list(argv), ["--workspace"])
    used = Path(given[-1]).expanduser() if given else used or out_workspace(start, environ)
    try:
        if used is None or not os.path.samefile(used, page[0]):
            return []
    except OSError:
        return []
    try:
        libs = UC.load_settings(environ).get("libs")
        return [str(Path(x).expanduser()) for x in libs if isinstance(x, str) and x.strip()
                and Path(x).expanduser().is_dir()] if isinstance(libs, list) else []
    except Exception:
        return []


# ------------------------------------------------------------------ checks before a command runs
LIB_CHECKED = {"triage", "librarian", "resolve", "kicad-export", "mcp", "ui", "dedupe", "where-used"}
LIB_FILE_OK = {"dedupe", "where-used"}        # these also read one library file (.DbLib .SchLib .PcbLib .kicad_mod ...)
OUT_CHECKED = {"init", "demo", "triage", "librarian", "kicad-export", "kicad-dblib",
               "export-parts", "dblib-sync"}
# commands that take the plan.json `ecadlib librarian` writes, never the BOM itself (a first-time user's usual slip:
# the BOM goes in, and the command answered "not valid JSON: Expecting value")
PLAN_ONLY = {"kicad-export", "altium-pkg", "review", "release-check", "resolve", "dblib-sync", "kicad-dblib",
             "approve", "parity", "export-parts", "dedupe", "fp-edit", "kicad-pcm"}
BOM_SUFFIXES = {".csv", ".tsv", ".xlsx", ".xlsm", ".xls", ".txt"}
SCHEMATIC_SUFFIXES = {".kicad_sch", ".sch", ".net", ".xml", ".prjpcb", ".schdoc"}       # (a BOM read from the drawing)
_VALUE_FLAGS = {"-o", "--out", "--to", "--lib", "--name", "--part", "--format", "--workspace", "--kicad", "--altium",
                "--bom", "--plan", "--allow", "--unallow", "--author", "--base-url", "--cache", "--comment", "--config",
                "--description", "--driver", "--dsn", "--homepage", "--identifier", "--keep", "--kinds", "--license",
                "--limit", "--message", "--models-var", "--pkg-version", "--prefix", "--project", "--reason", "--role",
                "--rules", "--schema", "--svn-url", "--user", "--win-dir", "-m", "--a365", "--kind", "--map",
                "--kicad-footprints"}   # the options these commands give a value


def _values(argv, flags):
    out, it = [], iter(argv)
    for a in it:
        if a == "--":
            break
        for f in flags:
            if a == f:
                v = next(it, None)
                if v is not None:
                    out.append(v)
            elif f.startswith("--") and a.startswith(f + "="):
                out.append(a.split("=", 1)[1])
            elif not f.startswith("--") and a.startswith(f) and len(a) > len(f) and not a.startswith("--"):
                out.append(a[len(f):])
    return out


def writable_problem(path):
    """None when `path` (a file or folder to be created) can be written, else a short reason."""
    p = Path(path).expanduser()
    q = p
    while not q.exists():
        if q.parent == q:
            break
        q = q.parent
    if q.exists() and not q.is_dir():
        if q == p:
            q = q.parent
        else:
            return f"{q} is a file, not a folder"
    try:
        with tempfile.TemporaryFile(dir=q, prefix=".ecadlib-probe-"):
            pass
    except OSError as e:
        return f"cannot write in {q} ({e.strerror or e})"
    return None


def preflight(cmd, argv, environ=None):
    """(message, hint) for a command line that cannot work (a --lib folder that does not exist, an output folder that
    cannot be written), or None. Runs before the command, so a typo gives one line instead of a silent empty result."""
    if any(a in ("-h", "--help") for a in argv):
        return None
    if cmd in LIB_CHECKED:
        for l in _values(argv, ["--lib"]):
            if not Path(l).expanduser().exists():
                return (f"library folder not found: {l}",
                        "fix --lib (or ECADLIB_LIB, or [setup] libs in ecadlib.toml); `ecadlib doctor` checks every path")
            if not Path(l).expanduser().is_dir() and cmd not in LIB_FILE_OK:   # a .kicad_sym itself would index nothing
                return (f"--lib must be a library folder, not a file: {l}",
                        f"give the folder it is in: --lib {Path(l).expanduser().parent}")
    if cmd in OUT_CHECKED:
        flags = ["--to"] if cmd == "dblib-sync" else ["-o", "--out"]
        for o in _values(argv, flags + (["--out"] if cmd == "dblib-sync" else [])):
            why = writable_problem(o)
            if why:
                return (f"cannot write the output {o}: {why}", "pick another -o / --out folder you can write to")
    if cmd in PLAN_ONLY:
        bom = _bom_given(argv)
        if bom:
            return (f"{bom} is a BOM, but `ecadlib {cmd}` takes the plan.json that `ecadlib librarian` writes",
                    f"run `ecadlib librarian {shell_word(bom)} -o out/lib` first, then `ecadlib {cmd} out/lib/plan.json ...` "
                    "(`ecadlib status` lists the plans in your workspace)")
    return None


def _bom_given(argv):
    """The plan argument (the first one that is not an option or an option's value, e.g. `dedupe --bom B.csv`)
    when it is an existing BOM file (.csv .xlsx ...); else None."""
    skip = False
    for a in argv:
        if a == "--":
            break
        if skip:
            skip = False
            continue
        if a.startswith("-"):
            skip = a in _VALUE_FLAGS
            continue
        p = Path(a).expanduser()
        return a if p.suffix.lower() in BOM_SUFFIXES and p.is_file() else None
    return None


# ------------------------------------------------------------------ after a librarian run
def bom_hint(err):
    """A fix line for a BOM the reader could not use ('' when there is nothing to add)."""
    t = str(err)
    if "no BOM header found" in t:
        return ("\n  hint: name a column MPN (or Manufacturer Part Number), Designator or Value; or map your headers in "
                "ecadlib.toml, e.g. [bom.columns] mpn = \"Part No\" (`ecadlib triage BOM` shows what was recognised)")
    if "the BOM file is empty" in t or "no part rows" in t or "no BOM lines found" in t:
        return "\n  hint: export the BOM again with its part rows (one row per part or per group of designators)"
    return f"\n  hint: {err.hint}" if getattr(err, "hint", "") else ""        # the reader's own (a PDF, a plan.json)


NET_RE = re.compile(r"(ProxyError|ConnectionError|ConnectTimeout|ReadTimeout|timed out|Name or service not known|"
                    r"Temporary failure in name resolution|proxy CONNECT refused|HTTP 403|HTTP 407|HTTP 429|"
                    r"Max retries exceeded|offline(?::| and) not (?:in cache|in the cache|cached|downloaded))", re.I)


def _folder_name(folder):
    from .datasheet import folder_name
    return folder_name(folder)


def blockers(rows, rules=None, offline=False):
    """[(message, fix)] for causes outside the parts that held them back: part sources that could not be reached, and
    the datasheet reader without an API key, and one field missing on many parts (a BOM without that column).
    rows: librarian.review_rows(items) (each has `part`, `tried`, and `status` / `why`)."""
    net, nokey, off, nolink = {}, [], [], []
    for r in rows:
        if r.get("status") == "held" and "no datasheet URL known" in str(r.get("tried") or ""):
            nolink.append(r["part"])
        for step in re.split(r";\s+(?=[a-z_]+[: ])", r.get("tried") or ""):
            src = step.split(":", 1)[0].split(" ", 1)[0].strip()
            m = NET_RE.search(step)
            if m and src:
                net.setdefault(src, [set(), m.group(0)])[0].add(r["part"])
            if "no API key" in step:
                nokey.append(r["part"])
            if "--offline: datasheet not read" in step:
                off.append(r["part"])
    out = []
    only = {}                                  # parts held for missing fields and nothing else (BOM columns short)
    for r in rows:
        reasons = [x.strip() for x in str(r.get("why") or "").split(";") if x.strip()]
        found = [re.fullmatch(r"(?:fields: )?(no datasheet link|([^;]+?) is empty)", x) for x in reasons]
        if r.get("status") == "held" and reasons and reasons[0].startswith("fields: ") and all(found):
            cols = tuple(dict.fromkeys("Datasheet" if m.group(1) == "no datasheet link" else m.group(2) for m in found))
            only.setdefault((cols, "; ".join(m.group(1) for m in found)), []).append(r["part"])
    for (cols, what), parts in sorted(only.items()):
        if len(parts) >= 3:
            col = " and ".join(cols)
            out.append((f"{len(parts)} parts are held only because of '{what}' ({', '.join(parts[:3])}"
                        f"{' ...' if len(parts) > 3 else ''})",
                        f"add {f'{col} columns' if len(cols) > 1 else f'a {col} column'} to the BOM" +
                        # never for the part number: without it nothing says which part the line is (audit U8)
                        (f", or take {col} out of [parameters] required in ecadlib.toml"
                         if set(cols) <= {"Datasheet", "Description"} else "")))
    for src, (parts, why) in sorted(net.items()):
        if offline:
            out.append((f"{src}: not in the download cache for {len(parts)} part(s) (--offline)",
                        "run once without --offline to fill the cache"))
        else:
            out.append((f"network: {src} could not be reached (or refused) for {len(parts)} part(s) ({why})",
                        "check your internet connection or proxy, or skip online lookups: --offline --sources standard"))
    if off:
        out.append((f"{len(set(off))} part(s) need the datasheet read by AI: --offline sends nothing to the model",
                    "run without --offline to read them"))
    if nolink:                                 # nothing for any reader, paid or free, to read (2026-11-25: a new user's
        nolink = list(dict.fromkeys(nolink))   # BOM with no datasheet column and no lookup keys held these with no word)
        folder = str(((rules or {}).get("datasheet") or {}).get("folder") or "").strip() if isinstance(rules, dict) else ""
        out.append((f"{len(nolink)} part(s) have no datasheet to read: no link in the BOM, and no part lookup found one "
                    f"({', '.join(nolink[:3])}{' ...' if len(nolink) > 3 else ''})",
                    "save each datasheet as <MPN>.pdf in " + (f"your [datasheet] folder ({_folder_name(folder)})" if folder else
                                                              "a folder and set folder under [datasheet] in ecadlib.toml")
                    + ", add a Datasheet column to the BOM, or add a free DigiKey or Mouser key so ecadlib can find "
                    "the links (docs/part-lookup-keys.md); then run the same command again"))
    from . import llm as LL
    held = sum(r.get("status") == "held" for r in rows)
    if held and reads_off(rules, paid=False):          # said when a read is asked for: an assistant's, or a key is there
        from .datasheet import settings
        if settings(rules).get("reader") == "assistant" or reader_key(rules)[1]:
            why, _, fix = reads_off(rules, paid=False).partition(". To switch them on, ")
            out.append((f"no datasheet was read for the {held} held part(s): {why}", fix))
    if nokey and LL.paid_off(rules):
        out.append((f"{len(set(nokey))} part(s) need the datasheet reader, and {LL.PAID_OFF.partition(': pick')[0]}",
                    "pick" + LL.PAID_OFF.partition(": pick")[2]))
    elif nokey:
        from .doctor import _ai_key_env
        env = _ai_key_env(rules)
        try:
            ep = LL.endpoint(rules if isinstance(rules, dict) else None, "datasheet")
            env = ep["key_env"] if ep["provider"] != "anthropic" and ep["key_env"] else env
            bedrock = ep.get("preset") == "bedrock"
        except Exception as e:
            from . import fallbacks as FB
            FB.note("[ai] / [datasheet] model setup did not resolve", e, instead=env)
            bedrock = False
        if bedrock:
            out.append((f"{len(set(nokey))} part(s) need the datasheet reader, but Amazon Bedrock has no AWS region or "
                        "credentials", "set [ai] region (or AWS_REGION) and AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY "
                        "(or an AWS CLI profile with botocore installed)"))
        else:
            out.append((f"{len(set(nokey))} part(s) need the datasheet reader, but {env} is not set",
                        f"add it on the setup page (`ecadlib setup`) or with `ecadlib keys set {env}`; with no key, add "
                        "--read-with-assistant to hand each read to an AI assistant you already use (free); or take "
                        "datasheet out of [sources] order in ecadlib.toml"))
    return out


SEARCH_FAILED = re.compile(r"[\w' ]+ refused the request \(\d+[^)]*\)|HTTP \d+|" + NET_RE.pattern, re.I)


def search_down(items, out, offline=False):
    """[(message, fix)], at most one: the JLCPCB / LCSC part search (it needs no key) gave no answer for some BOM lines of
    the run in `out`, read from its triage.csv. EasyEDA said so on the terminal, this search only in triage.md (audit
    2026-12-21, U15: 44 of 44 lines). Nothing is said when nothing is held."""
    import csv
    if not any(i.get("status") == "held" for i in items):
        return []
    try:
        with open(Path(out) / "triage.csv", encoding="utf-8-sig", newline="") as f:
            notes = [str(r.get("notes") or "") for r in csv.DictReader(f)]
    except (OSError, ValueError, csv.Error):
        return []
    lines, why = 0, ""
    for note in notes:
        said = [m.group(1) for n in note.split("; ") if (m := re.match(r"(?:jlcpcb|lcsc)_search: (.+)", n))]
        failed = [m.group(0) for x in said if (m := SEARCH_FAILED.search(x))]
        if failed and len(failed) == len(said):            # (one of the two answered: the line was looked up)
            lines, why = lines + 1, why or failed[0]
    if not lines:
        return []
    what = f"the JLCPCB / LCSC part search for {lines} of {len(notes)} BOM lines"
    if offline:
        return [(f"{what}: not in the download cache (--offline)", "run once without --offline to fill the cache")]
    return [(f"network: {what} was refused or could not be reached ({why})",
             "check your internet connection or proxy and run again online; or add a free DigiKey or Mouser key, which looks "
             "the same part numbers up (docs/part-lookup-keys.md)")]


def number_in_value(items, bom, rules=None):
    """[(message, fix)], at most one: three or more parts are held for a missing part number while their Value reads like
    one (STM32F405RGT6): the BOM keeps its part numbers in the column that is read as the Value (audit 2026-12-21, U6: 269
    of 586 real BOMs). A column with nothing but part numbers can be named in ecadlib.toml: the lines to paste. One that
    also holds plain values (10k, 100nF: all but two of the 269) cannot, those lines would lose their value, so there
    the part numbers need a column of their own."""
    import contextlib, io
    from . import bom_triage as T, messages as M, rules as RU
    number = lambda v: (bool(v) and "_" not in v               # (USB_C_Receptacle_USB2.0_14P: a KiCad symbol's name)
                        and not re.match(r"[\d.,]+ ?[pnuµμm][FH]", v)        # (10uFx10)
                        and T._part_number_shape(v) and not T._spec_token(v, units=True))
    found = []
    for it in items:
        if it.get("status") == "held" and any(r.startswith(M.NO_NUMBER_RAW) or M.explain(r)["code"] in M.NO_NUMBER
                                              for r in map(str, it.get("hold_reasons") or [])):
            v = next((str(p.get("value") or "").strip() for p in it.get("parameters") or [] if p.get("name") == "Value"), "")
            if number(v):
                found.append(v)
    if len(found) < 3:
        return []
    try:
        with contextlib.redirect_stderr(io.StringIO()):          # (the run already printed what the reader warns of)
            lines, cols = T.read_bom(bom, RU.bom_columns(rules), rules)
    except (OSError, ValueError):
        return []
    head, own = str((cols or {}).get("value") or "Value"), str((cols or {}).get("mpn") or "")
    message = (f"{len(found)} held parts have no part number, but their Value looks like one "
               f"({', '.join(found[:3])}{' ...' if len(found) > 3 else ''})")
    if Path(bom).suffix.lower() in SCHEMATIC_SUFFIXES:
        return [(message, "add a field named MPN with the part number to those symbols in the schematic, then run again")]
    if own:
        return [(message, f"copy the part numbers into the BOM's {own} column, then run again")]
    if all(number(str(ln.get("value") or "").strip()) for ln in lines if str(ln.get("value") or "").strip()):
        return [(message, f"the {head} column holds the part numbers: put these two lines in ecadlib.toml, then run again\n"
                          f"    [bom.columns]\n    mpn = {json.dumps(head, ensure_ascii=False)}")]
    return [(message, f"add a column named MPN to the BOM and copy the part numbers from the {head} column into it, then "
                      "run again")]


# ------------------------------------------------------------------ ecadlib demo
def build_demo(ws, tool="both", bom=None, log=print):
    """Build the demo library in Workspace `ws`, offline, from the bundled BOM (or `bom`). Returns a summary dict."""
    t0 = time.time()
    root = Path(ws.root)
    if root.resolve() == Path(root.resolve().anchor):
        raise ValueError(f"refusing to build the demo at the filesystem root ({root}); give a folder, e.g. -o ecadlib-demo")
    rules_f = root / "ecadlib.toml"
    if rules_f.exists() and not rules_f.read_bytes().decode("utf-8", "replace").startswith(DEMO_HEADER):
        raise ValueError(f"{root} has its own ecadlib.toml; the demo needs a folder of its own (e.g. -o ecadlib-demo)")
    if not rules_f.exists():                  # the demo's own rules: standard parts only, so a stray ecadlib.toml in a
        rules_f.write_text(                   # parent folder cannot change the result, and nothing goes on the network
            DEMO_HEADER + ": standard parts only, no network, no API keys.\n"
            "[sources]\norder = [\"standard\"]\n\n[setup]\n"
            f"tool = \"{tool}\"\nlibs = []\nworkspace = \".\"\n", encoding="utf-8")
    src = Path(bom) if bom else DEMO_BOM
    dest = root / "uploads" / "demo" / src.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    reset = None
    if dest.exists() and dest.read_bytes() != src.read_bytes():   # an edited copy from an earlier run: kept aside
        reset = dest.with_name(dest.name + ".edited")
        shutil.copyfile(dest, reset)
    if not dest.exists() or dest.read_bytes() != src.read_bytes():
        shutil.copyfile(src, dest)
    rel = ws.rel(dest)
    if reset:
        log(f"      note: {rel} was edited since the last demo run; it is reset to "
            f"{'the bundled sample' if not bom else src.name} and your edited copy is kept as {ws.rel(reset)}")
    log(f"[1/3] BOM: {rel} ({len(ws._read_bom(dest)[0])} lines)")    # the librarian's reader: XLSX, cp1252, ...
    log("[2/3] finding symbols and footprints (built-in standard parts; no network, no API key) ...")
    res = ws.librarian_run(rel, sources=["standard"])
    kicad = None
    if tool in ("kicad", "both"):
        log("[3/3] writing KiCad files (.kicad_sym, .pretty, lib tables, database library) ...")
        kicad = ws.kicad_dblib(rel, name=DEMO_NAME)
    else:
        log("[3/3] Altium files are written by step 2 (.SchLib / .PcbLib)")
    lib_dir = ws._librarian_dir(dest)
    par = ws.parity(rel, kicad=bool(kicad), name=DEMO_NAME) if tool in ("kicad", "both") else None   # both libraries agree
    if par:
        log(f"      KiCad / Altium parity: {par['counts']['match']} parts match, {par['counts']['mismatch']} differ ({par['report']})")
    altium = sorted(ws.rel(p) for p in (lib_dir / "models").glob("*/*") if p.suffix in (".SchLib", ".PcbLib"))
    return {"workspace": str(root), "bom": rel, "parts": res["parts"], "ready": res["ready"], "held": res["held"],
            "held_parts": [r["part"] for r in res["review"] if r["status"] != "ready"],
            "review": [r for r in res["reports"] if r.endswith("review.md")],
            "plan": ws.rel(lib_dir / "plan.json"), "altium": altium,
            "kicad": kicad and {"folder": kicad["folder"], "files": kicad["files"]},
            "parity": par and {"ok": par["ok"], "counts": par["counts"], "report": par["report"], "mismatches": par["mismatches"]},
            "seconds": round(time.time() - t0, 1)}


def demo_main(argv=None):
    ap = argparse.ArgumentParser(
        prog="ecadlib demo", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="build a small library from a bundled sample BOM, fully offline (no network, no API keys), "
                    "so you can see a real result in under a minute",
        epilog="examples:\n  ecadlib demo                       # writes ./ecadlib-demo\n"
               "  ecadlib demo -o /tmp/try --tool kicad\n  ecadlib demo --bom my_bom.csv      # your BOM, standard parts only")
    ap.add_argument("-o", "--out", "--workspace", dest="out", default="ecadlib-demo",
                    help="workspace folder to build in (default %(default)s); re-running reuses it")
    ap.add_argument("--tool", choices=TOOLS, default=None, help="which files to write (default: [setup] tool, else both)")
    ap.add_argument("--bom", help="use this BOM instead of the bundled sample (still offline, standard parts only)")
    ap.add_argument("--json", action="store_true", help="print the summary as JSON")
    a = ap.parse_args(argv)
    from .app import Workspace
    tool = a.tool
    if tool is None:
        try:
            tool = (RU.load().get("setup") or {}).get("tool") or "both"
        except RU.RulesError:
            tool = "both"
    from . import term as TM
    if a.bom:                                   # checked before the workspace folders are made
        p = Path(a.bom).expanduser()
        why = ("not found" if not p.exists() else "is a folder, not a BOM file" if not p.is_file()
               else "is empty" if not p.read_bytes().strip() else "")
        if why:
            print(f"ecadlib demo: {a.bom} {why}\n  hint: give a BOM file (CSV, TSV or XLSX), or leave out --bom for "
                  "the bundled sample", file=sys.stderr)
            return 2
        from .bom_triage import read_bom      # one the reader cannot use (no recognised columns, no part rows): also
        try:                                  # refused here, as the librarian does, not after the workspace is made
            lines, mapping = read_bom(p, RU.bom_columns(None))
            err = "" if lines and {"designator", "mpn", "value"} & set(mapping) else \
                f"{p.name}: the BOM has a header but no part rows" if lines == [] else f"{p.name}: no BOM header found"
        except (ValueError, OSError) as e:
            err = str(e)
        except Exception as e:                # pandas / csv / zip errors
            err = f"couldn't read {p.name} as a BOM table ({type(e).__name__}: {e}); save it as CSV or XLSX with a header row"
        if err:
            print(f"ecadlib demo: {err}" + bom_hint(err), file=sys.stderr)
            return 2
    say = (lambda *x: None) if a.json or TM.VERBOSITY < 0 else print   # -q: only the outcome
    say(f"ecadlib demo: building a small library in {a.out}/ from "
        f"{'the bundled sample BOM' if not a.bom else a.bom}, offline")
    ws = Workspace(a.out, offline=True)
    try:
        res = build_demo(ws, tool, a.bom, log=say)
    except ValueError as e:                     # a folder with someone's rules, or a BOM the reader cannot use
        if type(e) is not ValueError:           # a damaged workspace file (bad JSON, not text): the CLI's one line,
            raise                               # hint and --debug traceback
        print(f"ecadlib demo: {e}" + bom_hint(e), file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(res, indent=1))
        return 0
    from . import term as TM
    t = TM.Term()
    written = [(f"{a.out}/{res['plan']}", "the library plan"), (", ".join(f"{a.out}/{r}" for r in res["review"]), "review: what to check, part by part")]
    if res["altium"] and tool != "kicad":      # the librarian always writes them; --tool kicad does not point at them
        written.append((f"{a.out}/{Path(res['altium'][0]).parent.parent}/", f"{len(res['altium'])} Altium files (.SchLib, .PcbLib)"
                        + (", held parts' too" if res["held"] else "")))
    if res["kicad"]:
        kd = Path(res["workspace"]) / res["kicad"]["folder"]
        written.append((f"{a.out}/{res['kicad']['folder']}/", "KiCad: " + ", ".join(sorted(p.name + ("/" if p.is_dir() else "")
                                                                                   for p in kd.iterdir() if p.suffix in (".kicad_sym", ".pretty", ".kicad_dbl")))))
    t.summary(f"{res['parts']} parts: {res['ready']} ready, {res['held']} held in {res['seconds']} s"
              + (f" (held: {', '.join(res['held_parts'][:5])}{' ...' if len(res['held_parts']) > 5 else ''}"
                 + ("; that is expected, see the review)" if not a.bom else "; the review says why)") if res["held"] else ""),
              written=written,
              next=[(f"ecadlib status --workspace {shell_word(a.out)}", "one-screen summary"),
                    (f"ecadlib ui --workspace {shell_word(a.out)}", "look at it in the browser (held parts, sign-off, exports)"),
                    ("ecadlib init", "set up for your own libraries and BOMs")])
    return 0
