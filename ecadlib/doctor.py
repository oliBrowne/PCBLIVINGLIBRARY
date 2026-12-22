"""`ecadlib doctor`: one screen that says whether this machine is ready, each line OK / WARN / FAIL with a fix.

    ecadlib doctor [--workspace W] [--lib DIR ...] [--rules FILE] [--altium-menu ecadlib_menu.ini] [--json]

Checks: the Python version; the packages ecadlib needs (FAIL when missing) and the optional ones (pillow, pypdf) and
tools (pdftoppm, kicad-cli, git) (WARN only when a feature you turned on needs them: kicad-cli unless you only make
Altium libraries; kicad-cli is also found in KiCad's install folder when it is not on PATH); which API keys are set
(names only, never the values; Altium 365 warns only when configured, the optional part-lookup services are one
line); the rules file
(ecadlib.toml: which one is used and whether it is valid - errors name file:line where the line can be found); the
workspace (exists, writable); the library folders (--lib / $ECADLIB_LIB); [datasheet] folder, when set (WARN when it is
not a folder); the Altium menu's command= (--altium-menu, else an ecadlib_menu.ini in the current folder or
out/altium_menu): set, and the program it names runs `ecadlib --version`; with --altium-menu the workspace checked is
the ini's workspace= unless --workspace is given. Exit code 1 when any line is FAIL, else 0. --json prints {"ok", "checks": [{"check",
"level", "detail", "hint"}]}. Nothing is written except a temporary probe file in the workspace, removed at once."""
import argparse, importlib.util, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from . import userconfig as UC

LEVELS = ("OK", "WARN", "FAIL")
CORE = (("requests", "requests"), ("pandas", "pandas"), ("openpyxl", "openpyxl"), ("jsonschema", "jsonschema"),
        ("olefile", "olefile"), ("xlrd", "xlrd"))
OPTIONAL = (("PIL", "pillow", "visual-check pictures"), ("pypdf", "pypdf", "datasheet page trimming"),
            ("pdfplumber", "pdfplumber", "datasheet ordering tables read by column"),
            ("pypdfium2", "pypdfium2", "datasheet page pictures (pdftoppm works too)"),
            ("curl_cffi", "curl_cffi", "datasheet links a site refuses to scripts: Chrome's TLS fingerprint"),
            ("playwright", "playwright", "datasheet links a site refuses to scripts: a headless Edge / Chrome"))
TOOLS = (("pdftoppm", "datasheet page pictures when pypdfium2 is missing", "pip install pypdfium2, or install poppler-utils"),
         ("kicad-cli", "KiCad checks and SVG previews", "install KiCad 7 or newer"),
         ("git", "your name on sign-offs (git config user.name)", "install git"))


def _c(check, level, detail, hint=""):
    return {"check": check, "level": level, "detail": detail, "hint": hint}


def _toml_ok():
    try:
        from .rules import toml_module
        return toml_module() is not None
    except ImportError:
        return False


def check_python(v=None):
    v = tuple(v or sys.version_info[:3])
    s = ".".join(map(str, v))
    if v < (3, 10):
        return _c("python", "FAIL", f"Python {s}", "ecadlib needs Python 3.10 or newer")
    if v < (3, 11) and not (v == tuple(sys.version_info[:3]) and _toml_ok()):     # 3.10 reads TOML with tomli
        return _c("python", "WARN", f"Python {s}", "3.10 cannot read TOML without tomli: pip install tomli, "
                  "use ecadlib_rules.json, or Python 3.11+")
    return _c("python", "OK", f"Python {s}")


def _needs(tool, rules):
    """Does a feature that is turned on need this tool? (so a fresh install is not a page of warnings)"""
    r = rules if isinstance(rules, dict) else {}
    if tool in ("git", "pdftoppm"):
        return False
    if tool == "kicad-cli":
        return ((r.get("setup") or {}).get("tool") or "both") != "altium"
    return True


def _find_tool(tool, which):
    p = which(tool)
    if p or tool != "kicad-cli" or which is not shutil.which:
        return p
    try:
        from . import detect
        return detect.kicad_cli()
    except Exception:
        return None


def check_packages(find_spec=importlib.util.find_spec, which=shutil.which, rules=None):
    out = []
    missing = [pip for mod, pip in CORE if find_spec(mod) is None]
    out.append(_c("packages", "FAIL", f"missing: {', '.join(missing)}", f"pip install {' '.join(missing)}") if missing
               else _c("packages", "OK", ", ".join(pip for _, pip in CORE)))
    lacking = [pip for mod, pip, _ in OPTIONAL if find_spec(mod) is None]
    for mod, pip, why in OPTIONAL:
        hint = f"pip install {pip}"
        if len(lacking) > 1 and pip == lacking[0]:      # once, on the first: the one line that installs them all
            hint += ', or all of them at once: pip install "ecadlib[all]"'
        out.append(_c(f"optional {pip}", "OK", "installed") if pip not in lacking
                   else _c(f"optional {pip}", "WARN", f"not installed ({why})", hint))
    for tool, why, fix in TOOLS:
        p = _find_tool(tool, which)
        if p:
            out.append(_c(f"tool {tool}", "OK", p))
        elif _needs(tool, rules):
            out.append(_c(f"tool {tool}", "WARN", f"not found ({why})", fix))
        else:
            out.append(_c(f"tool {tool}", "OK", f"not installed; only needed for {why}"))
    return out


def key_services(rules=None):
    """[(service, [env var names], what it unlocks)] - the names come from the rules where the rules name them."""
    ds = _ai_key_env(rules)
    out = [("anthropic", [ds], "datasheet reader and visual check")] \
        if _ai_provider(rules) == "anthropic" and not _bedrock(rules) else []
    out += [("altium365", ["NEXAR_TOKEN"], "Altium 365 push")]
    try:
        from . import providers as P
        out += [(c.name, list(c.env), f"{c.name} part lookups") for c in P.ALL if c.env]
    except Exception:                                  # a missing package is reported by check_packages
        pass
    return out


def _ai_key_env(rules):
    """The variable the Claude key is read from: [datasheet] api_key_env, or [ai] api_key_env when [datasheet] keeps
    its default (as datasheet.require_key and ecadlib.llm.endpoint read it)."""
    try:
        from . import llm as LL
        ep = LL.endpoint(rules if isinstance(rules, dict) else None, "datasheet")
        if ep["provider"] == "anthropic" and ep["key_env"]:
            return ep["key_env"]
    except Exception as e:
        from . import fallbacks as FB
        FB.note("[ai] / [datasheet] model setup did not resolve", e, instead="[datasheet] api_key_env")
    return ((rules or {}).get("datasheet") or {}).get("api_key_env") or "ANTHROPIC_API_KEY"


def _bedrock(rules):
    """[ai] / [datasheet] use Claude through Amazon Bedrock (no Anthropic key)."""
    try:
        from . import llm as LL
        return LL.endpoint(rules if isinstance(rules, dict) else None, "datasheet").get("preset") == "bedrock"
    except Exception:
        return False


def _ai_provider(rules):
    try:
        from . import llm as LL
        return LL.endpoint(rules if isinstance(rules, dict) else None, "datasheet")["provider"]
    except Exception as e:
        from . import fallbacks as FB
        FB.note("[ai] / [datasheet] model setup did not resolve", e, instead="provider anthropic")
        return "anthropic"


def check_ai(rules=None, environ=None):
    """The model every AI feature uses ([ai], ecadlib.llm): provider, model, tier and rails, and whether its key
    variable is set (names only). Nothing is sent: the profile comes from the built-in table and ecadlib.toml."""
    from . import llm as LL
    from .llm import profiles as PR, rails as R
    environ = os.environ if environ is None else environ
    try:
        ep = LL.endpoint(rules if isinstance(rules, dict) else None, "datasheet")
    except LL.AIConfigError as e:
        return [_c("ai model", "FAIL", str(e), "fix [ai] in ecadlib.toml (docs/models.md)")]
    prof = PR.profile(ep["model"], ep["provider"], rules)
    plan = R.plan(prof, ep["assist"], ep["feedback_retry"])
    guide = [k for k in plan["rails"] if R.RAILS[k][0] != "support"]
    bedrock = ep.get("preset") == "bedrock"
    where = "Amazon Bedrock" if bedrock else "Anthropic API" if ep["provider"] == "anthropic" else \
        f"{ep['base_url']}" + (" (local)" if ep["local"] else "")
    out = [_c("ai model", "OK", f"{ep['model']} via {ep['name']} ({where}); {plan['tier']} tier, rails: "
                                f"{', '.join(guide) or 'support only'}")]
    if bedrock:                                        # AWS signs: a region and credentials, names only
        from .llm import bedrock as BR
        try:
            region = BR.region_of(ep.get("region"), environ)
            BR.credentials(environ)
            out.append(_c("ai key", "OK", f"AWS credentials found; region {region}"))
        except BR.BedrockError as e:
            out.append(_c("ai key", "WARN", f"{e} (datasheet reader and visual-check skipped)",
                          "docs/models.md, Amazon Bedrock"))
        return out
    if ep["provider"] == "anthropic":                  # its key is the `key anthropic` line below
        return out
    key = LL.key_for(ep, environ=environ)
    if ep["paid_off"]:
        out.append(_c("ai key", "OK", PAID_OFF))
    elif key == LL.NO_KEY:
        out.append(_c("ai key", "OK", "none needed (a server on this machine or your network)"))
    elif key:
        out.append(_c("ai key", "OK", f"{ep['key_env'] or 'ANTHROPIC_API_KEY'} set"))
    elif LL.key_refused(ep, environ):                  # review 2026-11-23 (2.2): the key may not go to this server
        out.append(_c("ai key", "WARN", f"{ep['key_env']} is not sent to {LL.KH.host_of(ep['base_url'])} (datasheet "
                                        "reader and visual-check skipped)", LL.key_refused(ep, environ)))
    elif _assistant_reads(rules):
        out.append(_c("ai key", "OK", f"{ep['key_env']} not set; not needed: your own assistant reads the datasheets "
                                      "([datasheet] reader = \"assistant\")"))
    else:
        out.append(_c("ai key", "WARN", f"{ep['key_env']} not set (datasheet reader and visual-check skipped)",
                      key_hint(ep["key_env"]) + f"; {NO_KEY_HINT}"))
    return out


# no key at all: the datasheet reads are handed to an AI assistant the person already uses (ds_assistant), free
NO_KEY_HINT = ("or no key at all: `ecadlib librarian BOM --read-with-assistant` hands each datasheet read to an AI "
               "assistant you already use (free)")


PAID_OFF = "not used: paid AI reads are switched off ([ai] paid_reads = false; the setup page switches them on)"


def _assistant_reads(rules):
    """[datasheet] reader = "assistant" (or ECADLIB_DATASHEET_READER=assistant): no model key is needed."""
    try:
        from . import datasheet as D
        return D.settings(rules if isinstance(rules, dict) else None).get("reader") == "assistant"
    except Exception:
        return False


def key_hint(name):
    """How to set a key on any OS (the setup page, or `ecadlib keys set`); ecadlib.toml only ever holds the name."""
    from .userconfig import key_hint as h
    return h(name) + " (ecadlib.toml keeps only the name, never the key)"


def _configured(name, rules):
    """Is the feature behind this key turned on? Unset keys of features nobody uses are not warnings."""
    r = rules if isinstance(rules, dict) else {}
    if name == "altium365":
        return bool((r.get("altium365") or {}).get("workspace"))
    return True


def check_keys(rules=None, environ=None):
    environ = os.environ if environ is None else environ
    out, lookups = [], []
    from .firstrun import reads_off
    from .llm import paid_off
    if reads_off(rules, paid=False):                   # the free reads are recommended below: they are off here
        out.append(_c("datasheet reads", "WARN", *reads_off(rules, paid=False).split(". ", 1)))
    for name, env, why in key_services(rules):
        ok = all(UC.secret(e, environ) for e in env)
        if name == "altium365" and not ok:             # Altium 365 commands use only NEXAR_TOKEN / the sign-in: a
            from . import nexar_signin as NS           # stored Nexar app alone is not a token (signed out, expired)
            app = bool(UC.secret("NEXAR_CLIENT_ID", environ) and UC.secret("NEXAR_CLIENT_SECRET", environ))
            if _configured(name, rules):
                out.append(_c(f"key {name}", "WARN", "NEXAR_TOKEN not set and not signed in" + (
                    " (your Nexar app is stored)" if app else "") + f" ({why} skipped)", NS.hint()))
            else:
                out.append(_c(f"key {name}", "OK", f"NEXAR_TOKEN not set; only needed for {why}"))
            continue
        if why.endswith("part lookups"):                 # optional extra sources: one line for all of them
            lookups.append((name, env, ok))
            continue
        if name == "anthropic" and paid_off(rules):
            out.append(_c(f"key {name}", "OK", PAID_OFF, NO_KEY_HINT.replace("or no key at all", "free")))
        elif ok:
            out.append(_c(f"key {name}", "OK", f"{' + '.join(env)} set"))
        elif name == "anthropic" and _assistant_reads(rules):
            out.append(_c(f"key {name}", "OK", f"{' + '.join(env)} not set; not needed: your own assistant reads the "
                                                "datasheets ([datasheet] reader = \"assistant\")"))
        elif _configured(name, rules):
            out.append(_c(f"key {name}", "WARN", f"{' + '.join(env)} not set ({why} skipped)", key_hint(env[0])
                          + ("; NEXAR_CLIENT_ID + NEXAR_CLIENT_SECRET also work" if name == "altium365" else "")
                          + (f"; {NO_KEY_HINT}" if name == "anthropic" else "")))
        else:
            out.append(_c(f"key {name}", "OK", f"{' + '.join(env)} not set; only needed for {why}"))
    if lookups:
        have = [n for n, _, ok in lookups if ok]
        rest = [f"{n} ({' + '.join(e)})" for n, e, ok in lookups if not ok]
        out.append(_c("key part lookups", "OK", (f"set: {', '.join(have)}" if have else "none set")
                      + (f"; optional, not set: {', '.join(rest)}" if rest else "")
                      + ("" if have else " (KiCad, EasyEDA/LCSC and standard parts need no key)"),
                      ("test them: ecadlib keys check; " if have else "")
                      + "how to get DigiKey / Mouser / Nexar keys: the setup page's Part lookups card, or docs/part-lookup-keys.md"))
    return out


AI_KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY")


def check_key_safety(rules=None, environ=None):
    """A paid AI key that only an environment variable holds: every program started from that environment can read
    it, and some (coding assistants, SDKs) use ANTHROPIC_API_KEY / OPENAI_API_KEY on their own and bill it. ecadlib
    reads its own key store first and never sets a variable; this says when the key is still in one."""
    names = set(AI_KEYS)
    for sec in ("datasheet", "ai"):
        v = ((rules if isinstance(rules, dict) else {}).get(sec) or {}).get("api_key_env")
        if v:
            names.add(v)
    env_only = sorted(n for n in names if UC.key_source(n, environ) == "environment")
    if not env_only:
        return []
    return [_c("key safety", "WARN", f"{', '.join(env_only)} comes from an environment variable: other programs you run "
               "can read it and spend your credit (for example a coding assistant that uses ANTHROPIC_API_KEY)",
               f"store it for ecadlib only with `ecadlib keys set {env_only[0]}` (or the setup page), then remove the "
               "variable (Windows: System > Environment Variables; a shell: your profile)")]


def locate(err, path):
    """Line number in `path` that a RulesError message points at (TOML syntax errors carry it; validation errors name
    a key such as footprint.density or [section]), or None."""
    m = re.search(r"at line (\d+)", err)
    if m:
        return int(m.group(1))
    try:
        from . import rules as RU
        lines = RU.read_file(path).splitlines()
    except (OSError, ValueError):
        return None
    m = re.search(re.escape(str(path)) + r": (\S+)", err)
    if not m:
        return None
    key = m.group(1)
    if key.startswith("[") and key.endswith("]"):
        want = key.strip("[]")
        return next((n for n, l in enumerate(lines, 1) if re.match(r"\s*\[+\s*" + re.escape(want) + r"\s*\]", l)), None)
    parts = [p for p in re.split(r"[.\[\]]", key) if p and not p.isdigit()]
    if len(parts) < 2:
        return None
    leaf, header = parts[-1], ""
    kre = re.compile(r'\s*["\']?' + re.escape(leaf) + r'["\']?\s*=')
    fallback = None
    for n, l in enumerate(lines, 1):
        h = re.match(r"\s*\[+\s*([^\]]+?)\s*\]", l)
        if h:
            header = h.group(1).replace('"', "")
            continue
        if kre.match(l):
            if header == ".".join(parts[:-1]):
                return n
            if header.split(".")[0] == parts[0] and fallback is None:
                fallback = n
    if fallback:
        return fallback
    want = ".".join(parts[:-1])                      # the key is in a sub-table header: [naming.by_category]
    return next((n for n, l in enumerate(lines, 1) if re.match(r"\s*\[+\s*" + re.escape(want) + r"\s*\]", l)), None)


def check_rules(path=None, workspace=None):
    """(check, rules dict or None)."""
    from . import rules as RU
    try:
        f = Path(path) if path else None
        if f is None and workspace is not None:
            f = next((Path(workspace) / n for n in RU.FILES if (Path(workspace) / n).is_file()), None)
        if f is None:
            f = RU.find(workspace if workspace is not None else ".")
    except RU.RulesError as e:                         # ECADLIB_CONFIG names a missing file
        return _c("rules", "FAIL", str(e), "fix or unset ECADLIB_CONFIG"), None
    if f is None:
        return _c("rules", "OK", "no ecadlib.toml found: ecadlib's defaults",
                  "`ecadlib init` writes one from your existing libraries"), RU.load({})
    if not f.is_file():
        return _c("rules", "FAIL", f"{f}: not found", "check the --rules path"), None
    try:
        r = RU.load(f)
    except RU.RulesError as e:
        n = locate(str(e), f)
        where = f"{f}:{n}" if n else str(f)
        msg = str(e)
        msg = msg[len(str(f)) + 2:] if msg.startswith(str(f) + ": ") else msg
        return _c("rules", "FAIL", f"{where}: {msg}", "fix that line; `ecadlib rules show` lists every key and its default"), None
    src = " (from ECADLIB_CONFIG)" if os.environ.get("ECADLIB_CONFIG") and not path else ""
    return _c("rules", "OK", f"{f}{src}: valid"), r


def check_workspace(ws):
    p = Path(ws).expanduser()
    if not p.exists():
        return _c("workspace", "OK", f"{p.resolve()}: does not exist yet; created on first use")
    if not p.is_dir():
        return _c("workspace", "FAIL", f"{p.resolve()}: not a folder", "point --workspace (or ECADLIB_WORKSPACE) at a folder")
    try:
        with tempfile.NamedTemporaryFile(dir=p, prefix=".ecadlib-doctor-"):
            pass
    except OSError as e:
        return _c("workspace", "FAIL", f"{p.resolve()}: not writable ({e.strerror or e})", "fix the folder's permissions")
    return _c("workspace", "OK", f"{p.resolve()}: writable")


def check_formats(ws):
    """Files written by another ecadlib version (ecadlib/migrate.py): older -> `ecadlib migrate`; newer -> upgrade."""
    from . import migrate as MG
    try:
        rows = MG.scan(ws, max_depth=4)
    except OSError as e:
        return _c("file formats", "WARN", f"could not scan {ws} ({e})")
    new = [r for r in rows if r["state"] in ("new", "error")]
    old = [r for r in rows if r["state"] == "old"]
    if new:
        r = new[0]
        if r["state"] == "error":                    # a damaged file, not a newer ecadlib
            try:
                where = Path(r["path"]).resolve().relative_to(Path(ws).resolve()).as_posix()
            except (OSError, ValueError):
                where = r["path"]
            err = r.get("error") or "unreadable"
            err = err[len(r["path"]) + 2:] if err.startswith(r["path"] + ": ") else err   # a stamp's names its path
            return _c("file formats", "FAIL", f"{where}: {err}",
                      f"restore {MG.STAMP} {MG.STAMP_FIX}" if r["kind"] == "stamp" else
                      "restore it from a backup or version control, or delete its folder and run the step that made it again")
        return _c("file formats", "FAIL", r.get("error") or f"{r['path']}: made by ecadlib {r['made_by'] or '?'} "
                  f"({r['kind']} schema {r['version']})", MG.UPGRADE)
    if old:
        return _c("file formats", "WARN", f"{len(old)} file(s) from an older ecadlib ({', '.join(sorted({r['kind'] for r in old}))})",
                  "they are migrated when used; `ecadlib migrate` does it now (backups in .ecadlib_backup/)")
    return _c("file formats", "OK", f"{len(rows)} versioned file(s), all current")


def _lib_summary(p):
    try:
        sym = sum(1 for _ in p.glob("*.kicad_sym")) + sum(1 for _ in p.glob("*/*.kicad_sym"))
        fp = sum(1 for _ in p.glob("*.pretty")) + sum(1 for _ in p.glob("*/*.pretty"))
        al = sum(1 for _ in p.glob("*.SchLib")) + sum(1 for _ in p.glob("*.PcbLib")) + sum(1 for _ in p.glob("*.DbLib"))
    except OSError:
        return ""
    return ", ".join(f"{n} {k}" for n, k in ((sym, ".kicad_sym"), (fp, ".pretty"), (al, "Altium libs")) if n) or "no library files at the top"


def check_paths(libs=(), rules=None):
    out = []
    named = [("lib", l, "FAIL") for l in libs]
    for what, l, bad in named:
        p = Path(str(l)).expanduser()
        if p.exists() and not p.is_dir():
            out.append(_c(what, bad, f"{p}: a file, not a library folder (nothing in it would be indexed)",
                          f"give the folder it is in: {p.parent}"))
        elif p.exists():
            out.append(_c(what, "OK", f"{p} ({_lib_summary(p)})"))
        else:
            out.append(_c(what, bad, f"{p}: not found", "fix the path (relative paths start at the current folder)"))
    if not libs:
        out.append(_c("lib", "OK", "no library folder of yours given: ecadlib builds a new library (to reuse your parts, "
                                   "add your folders on the setup page, under [setup] libs in ecadlib.toml, or with "
                                   "`ecadlib init --lib FOLDER --force`, which keeps the old file as .bak)"))
    return out


def check_datasheet_folder(rules=None):
    """[datasheet] folder (PDFs you downloaded by hand): a name that is not a folder (a typo), a home folder that is not
    there (~nosuchuser/x) or a folder this terminal may not read is a WARN, since a run that finds no file there just
    goes on to the links (datasheet.local_datasheet). No line when it is not set."""
    folder = str((((rules if isinstance(rules, dict) else {}).get("datasheet")) or {}).get("folder") or "").strip()
    if not folder:
        return []
    fix = "fix [datasheet] folder in ecadlib.toml (relative paths start at the folder you run ecadlib in)"
    try:
        p = Path(folder).expanduser()
    except RuntimeError:                              # '~nosuchuser/datasheets': no such user, so no home folder
        return [_c("datasheet folder", "WARN", f"{folder}: no such home folder (the PDFs you downloaded by hand are not "
                   "read)", fix)]
    try:
        if not p.is_dir():
            return [_c("datasheet folder", "WARN", f"{p}: " + ("not a folder" if p.exists() else "not found") + " (the "
                       "PDFs you downloaded by hand are not read)", fix)]
        n = sum(1 for f in p.iterdir() if f.suffix.lower() == ".pdf")
    except OSError as e:                              # no access (chmod, macOS privacy settings, a Windows ACL)
        return [_c("datasheet folder", "WARN", f"{p}: cannot be read ({e.strerror or type(e).__name__})",
                   "let this terminal read the folder (its permissions; macOS: System Settings > Privacy & Security > "
                   "Files and Folders) or " + fix.split(" (")[0])]
    return [_c("datasheet folder", "OK", f"{p} ({n} PDF{'s' if n != 1 else ''})")]


MENU_INI = "ecadlib_menu.ini"


def find_menu_ini(given=None, cwd="."):
    """The ecadlib_menu.ini to check: --altium-menu (the file or its folder), else one in the current folder or in
    out/altium_menu (`ecadlib altium-menu build`'s default --out). None when there is none."""
    if given:
        p = Path(given).expanduser()
        return p / MENU_INI if p.is_dir() else p
    return next((p for p in (Path(cwd) / MENU_INI, Path(cwd) / "out" / "altium_menu" / MENU_INI) if p.is_file()), None)


def split_command(cmd):
    """'"C:\\x y\\python.exe" -m ecadlib' -> ['C:\\x y\\python.exe', '-m', 'ecadlib'] (cmd.exe's quoting: a quoted
    program, then words)."""
    cmd = cmd.strip()
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        if end < 0:
            return [cmd[1:]]
        return [cmd[1:end]] + cmd[end + 1:].split()
    return cmd.split()


def check_altium_menu(ini, run=subprocess.run, which=shutil.which, probe=True):
    """command= of the Altium menu's settings: empty (the runner searches PATH, py -3, python, which misses a venv),
    a program that does not exist, or one that does not run ecadlib. probe=False: only check that the program exists,
    never start it (an ini found by itself in the current folder may come from a downloaded project)."""
    from .altium_menu import default_command, load_command
    ini = Path(ini)
    example = default_command() or '"C:\\...\\python.exe" -m ecadlib'
    fix = (f"set command={example} in {ini}, or run `ecadlib altium-menu build --out <that folder>` again with the "
           "Python that has ecadlib (it fills an empty command=)")
    if not ini.is_file():
        return _c("altium menu", "FAIL", f"{ini}: not found", "give the ecadlib_menu.ini of your menu folder")
    cmd = load_command(ini)
    if not cmd:
        return _c("altium menu", "WARN", f"{ini}: command= is empty, so the menu looks for ecadlib on PATH, then py -3, then "
                                         "python; an install in a virtual environment (venv) is found by none of them", fix)
    argv = split_command(cmd)
    exe = argv[0] if argv else ""
    base = ini.resolve().parent                      # the menu's runner starts command= there, so it is tried there too:
    given = (os.sep in exe or "/" in exe or "\\" in exe) and (base / exe).is_file()    # the folder doctor is run in can
                                                     # be a project's, whose json.py Python would import (SEC-14)
    if which is shutil.which:                        # PATH only: an ecadlib / py in the current folder is not what the
        from .progpath import find as which          # menu would run, and is never run here (review 2026-11-23, 2.6)
    found = base / exe if given else which(exe) if exe else None
    if not found:
        return _c("altium menu", "FAIL", f"{ini}: command= {cmd}: {exe or '(nothing)'} does not exist", fix)
    if not probe:
        return _c("altium menu", "OK", f"{ini}: command= {cmd} (found; not run: give --altium-menu {ini} to try it)")
    try:
        r = run([str(found)] + argv[1:] + ["--version"], capture_output=True, text=True, timeout=60, cwd=str(base),
                env={**os.environ, "PYTHONSAFEPATH": "1"})
        out = ((r.stdout or "") + (r.stderr or "")).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return _c("altium menu", "FAIL", f"{ini}: command= {cmd} did not run ({e})", fix)
    if r.returncode != 0 or "ecadlib" not in out:
        return _c("altium menu", "FAIL", f"{ini}: command= {cmd} does not run ecadlib: {out.splitlines()[-1] if out else r.returncode}", fix)
    return _c("altium menu", "OK", f"{ini}: command= {cmd} ({out.splitlines()[-1]})")


def menu_workspace(ini):
    """workspace= of an ecadlib_menu.ini, resolved against its folder as the menu resolves it; None when unreadable."""
    import configparser
    try:
        from .altium_menu import load_config
        return load_config(ini)["workspace"] if Path(ini).is_file() else None
    except (OSError, KeyError, ValueError, ImportError, configparser.Error):
        return None


def run(workspace=None, libs=(), rules_path=None, environ=None, altium_menu=None):
    """workspace: None = the workspace= of the --altium-menu ini when one is given, else $ECADLIB_WORKSPACE, else
    ./ecadlib_workspace."""
    menu = find_menu_ini(altium_menu)
    if workspace is None:
        env = os.environ if environ is None else environ
        workspace = (altium_menu and menu is not None and menu_workspace(menu)) or env.get("ECADLIB_WORKSPACE") or "ecadlib_workspace"
    workspace = str(workspace)
    rc, rules = check_rules(rules_path, workspace if Path(workspace).is_dir() else None)
    checks = [check_python()] + check_packages(rules=rules)
    checks.append(rc)
    checks += check_ai(rules, environ) if rules is not None else \
        [_c("ai model", "WARN", "not checked: ecadlib.toml did not load, so the model it names is unknown",
            "fix the rules line above, then run doctor again")]           # never the default model as OK
    checks += check_keys(rules, environ)
    checks += check_key_safety(rules, environ)
    checks.append(check_workspace(workspace))
    if Path(workspace).is_dir():
        checks.append(check_formats(workspace))
    checks += check_paths(libs, rules)
    checks += check_datasheet_folder(rules)
    if menu is not None:
        checks.append(check_altium_menu(menu, probe=bool(altium_menu)))   # run its command only when named
    return {"ok": not any(c["level"] == "FAIL" for c in checks), "checks": checks}


def render(rep, styled=False, width=None, verbosity=0):
    """Outcome first, then what must be fixed, then what is optional, then what is fine (each with its fix on the next
    line). styled: glyphs + colour (a terminal); -q: only the outcome and the problems."""
    import io
    from . import term as TM
    buf = io.StringIO()
    t = TM.Term(buf, styled=styled, width=width, verbosity=verbosity)
    t.unicode = styled and TM._can_encode(sys.stdout)     # the text is printed there: no glyph a cp1252 console lacks
    n = {lv: sum(c["level"] == lv for c in rep["checks"]) for lv in LEVELS}
    st = {"FAIL": "failed", "WARN": "warn", "OK": "ok"}
    head = ("Ready to use." if not n["FAIL"] else f"Not ready: {n['FAIL']} problem{'s' if n['FAIL'] != 1 else ''} to fix first.") \
        + (f" {n['WARN']} optional thing{'s' if n['WARN'] != 1 else ''} not set up." if n["WARN"] else "")
    t.write(t.bold(head))
    for lv, title in (("FAIL", "Fix these:"), ("WARN", "Optional (works without them):"), ("OK", "Fine:")):
        group = [c for c in rep["checks"] if c["level"] == lv]
        if not group or (lv != "FAIL" and t.quiet):     # -q: the outcome and the problems, no empty headings
            continue
        t.write("\n" + title)
        rows = []
        for c in group:
            rows.append([t.status(st.get(lv, "info"), lv) if styled else lv, c["check"], c["detail"]])
            if c["hint"] and lv != "OK":
                rows.append(["", "", f"-> {c['hint']}"])
        t.table(rows, indent=0, level=-1)
    t.write(f"\n{n['OK']} ok, {n['WARN']} warning(s), {n['FAIL']} failure(s)")
    return buf.getvalue().rstrip("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ecadlib doctor", description="check this machine's ecadlib setup (OK / WARN / FAIL)")
    ap.add_argument("--workspace", help="workspace to check (default: the --altium-menu ini's workspace=, else "
                                        "$ECADLIB_WORKSPACE, else ./ecadlib_workspace)")
    ap.add_argument("--lib", action="append", default=[], help="KiCad library folder to check (repeatable; default $ECADLIB_LIB)")
    ap.add_argument("--rules", help="rules file to check (default: the workspace's, then ECADLIB_CONFIG, then the search)")
    ap.add_argument("--altium-menu", metavar="INI", help="the Altium menu's ecadlib_menu.ini (or its folder) to check "
                                                         "(default: one in the current folder or out/altium_menu)")
    ap.add_argument("--json", action="store_true", help='print {"ok", "checks": [{"check", "level", "detail", "hint"}]}')
    a = ap.parse_args(argv)
    rep = run(a.workspace, a.lib, a.rules, altium_menu=a.altium_menu)
    if a.json:
        print(json.dumps(rep, indent=2))
    else:
        from . import term as TM
        TM._print_safe(render(rep, TM.wants_style(sys.stdout), TM.term_width(sys.stdout), TM.VERBOSITY), sys.stdout)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
