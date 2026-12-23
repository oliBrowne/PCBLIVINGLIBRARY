"""Install an exported KiCad library into KiCad itself, so every project sees it (no per-project copy).

    ecadlib kicad-install DIR [--name LIB] [--nick NICK] [--kicad 9.0] [--var ECADLIB_DIR_LIB] [--dry-run]
    ecadlib kicad-install DIR --uninstall

DIR is what `ecadlib kicad-export -o DIR --name LIB` wrote (LIB.kicad_sym, LIB.pretty, LIB.3dshapes). For each KiCad
version found on this computer (or the one --kicad names) this edits KiCad's own per-user files, the same ones
Preferences > Manage Symbol / Footprint Libraries and Configure Paths edit:

    sym-lib-table, fp-lib-table   one row LIB each (uri ${VAR}/LIB.kicad_sym, ${VAR}/LIB.pretty); every other row,
                                  their order and layout are kept. A row LIB of your own that points somewhere
                                  else is never replaced (the install stops for that KiCad and says so). The
                                  file as it was before ecadlib first changed it is kept as *.ecadlib-bak and
                                  never written over; later copies are *.ecadlib-bak-2, -3, ...
    kicad_common.json             the path variable VAR = DIR (environment > vars), other settings kept

The footprints' 3D models resolve through the same variable when they were exported with `--models-var VAR`
(`kicad-export --install` does both). Footprints that point at ${KIPRJMOD}/... find their models only inside the
export folder's own project; the result says so.

Where KiCad keeps those files: %APPDATA%\\kicad\\N.0 (Windows), ~/Library/Preferences/kicad/N.0 (macOS),
$XDG_CONFIG_HOME/kicad/N.0 or ~/.config/kicad/N.0 (Linux), the Flatpak's ~/.var/app/org.kicad.KiCad/config/kicad/N.0,
or $KICAD_CONFIG_HOME/N.0 when that is set. A version whose global tables do not exist yet (KiCad never started,
or its first-start "copy the default library table" step was skipped) is set up from that KiCad's own template
tables when they are found; otherwise it is skipped with a message (writing a table with only our row would hide
KiCad's own libraries). KiCad 7 cannot read the KiCad 8 symbol format: its row points at LIB.kicad7.kicad_sym, a
converted copy written next to the library.

KiCad reads these files when it starts: restart KiCad (all its windows) after installing. KiCad also writes
kicad_common.json when it closes, so close KiCad before installing, or the variable may be lost."""
import argparse, json, os, re, shlex, shutil, sys
from pathlib import Path

from . import fsutil, sexpr

TABLES = (("sym", "sym-lib-table", "sym_lib_table"), ("fp", "fp-lib-table", "fp_lib_table"))
MIN_MAJOR = 7


def var_name(lib):
    """The KiCad path variable for a library: ECADLIB_DIR_<LIB> in KiCad's variable alphabet (A-Z, 0-9, _). KiCad
    puts its path variables into the environment of what it starts (the ecadlib window runs ecadlib), so the name
    never matches one of ecadlib's own settings (ECADLIB_LIB, ECADLIB_HOME, ...)."""
    return "ECADLIB_DIR_" + (re.sub(r"[^A-Z0-9]+", "_", str(lib).upper()).strip("_") or "LIB")


def _vars(folder):
    """KiCad's path variables ({name: folder}) in one version's settings folder; {} when they cannot be read."""
    try:
        env = _common(folder)[1].get("environment")
    except (ValueError, OSError):
        return {}
    vs = env.get("vars") if isinstance(env, dict) else None
    return vs if isinstance(vs, dict) else {}


def _same_folder(a, b):
    norm = lambda p: os.path.normcase(os.path.normpath(str(p)))
    try:
        return norm(a) == norm(b) or os.path.samefile(a, b)
    except OSError:
        return False


def users_of(var, text, nick):
    """The names of the other libraries in a KiCad library table whose rows start from the path variable `var`."""
    return sorted({n for _, _, n, _, uri in _rows(text) if n != nick and uri.startswith(f"${{{var}}}/")})


def own_var(nick, folder, kicad=None, environ=None, home=None, platform=None):
    """The path variable for the library `nick` in `folder`: the one its row in KiCad has for this folder already, else
    var_name(nick), unless another library in another folder uses that one (acme-parts and acme_parts both give
    ECADLIB_DIR_ACME_PARTS, X8): then with 6 hex of this folder, the same on every run."""
    import hashlib
    folder, var, taken = Path(folder).resolve(), var_name(nick), False
    for _, d in config_dirs(kicad, environ, home, platform):
        values = _vars(d)
        for _, fname, _ in TABLES:
            try:
                text = (Path(d) / fname).read_text(encoding="utf-8")
                rows = _rows(text)
            except (OSError, ValueError):
                continue
            for _, _, name, _, uri in rows:
                m = re.match(r"\$\{(ECADLIB_DIR_\w+)\}/", uri)
                if m and name == nick and values.get(m.group(1)) and _same_folder(values[m.group(1)], folder):
                    return m.group(1)
            taken |= bool(users_of(var, text, nick)) and bool(values.get(var)) and not _same_folder(values[var], folder)
    tag = hashlib.sha256(os.path.normcase(folder.as_posix()).encode("utf-8")).hexdigest()[:6].upper()
    return f"{var}_{tag}" if taken else var


def _one_at_a_time(fn):
    """KiCad's settings are read, changed and written back whole: one ecadlib at a time on this computer, or two installs
    lose each other's rows (X8)."""
    import functools, inspect
    args = inspect.signature(fn)

    @functools.wraps(fn)
    def run(*a, **k):
        if args.bind(*a, **k).arguments.get("dry_run"):      # writes nothing, not even the lock's file
            return fn(*a, **k)
        with fsutil.computer_lock("kicad-settings"):
            return fn(*a, **k)
    return run


def check_var(var):
    """ValueError unless `var` can name the library folder: a KiCad variable name that is not KiCad's own
    (KIPRJMOD, KICADn_...) nor one of ecadlib's settings (any other ECADLIB_...)."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", var or ""):
        raise ValueError(f"{var!r} is not a KiCad path variable name (letters, digits and _)")
    u = var.upper()
    if u == "KIPRJMOD" or re.match(r"KICAD\d*_", u) or (u.startswith("ECADLIB_") and not u.startswith("ECADLIB_DIR_")):
        raise ValueError(f"{var} is taken (KiCad's own, or one of ecadlib's settings): use e.g. {var_name('mylib')}")
    return var


def _platform(platform=None):
    return platform or ("windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux")


def config_bases(environ=None, home=None, platform=None):
    """KiCad's per-user configuration roots on this computer, most specific first (each holds N.0 folders)."""
    environ = os.environ if environ is None else environ
    home = Path(home) if home else Path.home()
    if environ.get("KICAD_CONFIG_HOME"):
        return [Path(environ["KICAD_CONFIG_HOME"])]
    p = _platform(platform)
    if p == "windows":
        bases = [Path(environ["APPDATA"]) / "kicad"] if environ.get("APPDATA") else [home / "AppData" / "Roaming" / "kicad"]
    elif p == "macos":
        bases = [home / "Library" / "Preferences" / "kicad"]
    else:
        bases = [Path(environ.get("XDG_CONFIG_HOME") or home / ".config") / "kicad",
                 home / ".var" / "app" / "org.kicad.KiCad" / "config" / "kicad"]
    return bases


def _major(series):
    m = re.match(r"(\d+)\.", str(series) + ".")
    return int(m.group(1)) if m else 0


def config_dirs(kicad=None, environ=None, home=None, platform=None):
    """[(series, folder)] of the KiCad versions to install into: every N.0 folder (N >= 7) that exists, newest
    first; with kicad="9.0" (or "9") only that one, created under the first root when it does not exist yet."""
    bases = config_bases(environ, home, platform)
    if kicad:
        series = str(kicad) if "." in str(kicad) else f"{kicad}.0"
        for b in bases:
            if (b / series).is_dir():
                return [(series, b / series)]
        return [(series, bases[0] / series)]
    found = {}
    for b in bases:
        for d in b.glob("*.*") if b.is_dir() else []:
            if d.is_dir() and re.fullmatch(r"\d+\.\d+", d.name) and _major(d.name) >= MIN_MAJOR:
                found.setdefault(d.name, d)
    return sorted(found.items(), key=lambda kv: tuple(map(int, kv[0].split("."))), reverse=True)


def template_dirs(series, environ=None, platform=None, program_files=None):
    """Folders that may hold KiCad `series`' template sym-lib-table / fp-lib-table (its installer's share folder)."""
    environ = os.environ if environ is None else environ
    major = _major(series)
    out = [Path(environ[k]) for k in (f"KICAD{major}_TEMPLATE_DIR",) if environ.get(k)]
    p = _platform(platform)
    if p == "windows":
        from .detect import _program_files
        for pf in (_program_files(environ) if program_files is None else program_files):
            out.append(Path(pf) / "KiCad" / series / "share" / "kicad" / "template")
    elif p == "macos":
        out.append(Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/template"))
    else:
        out += [Path("/usr/share/kicad/template"), Path("/usr/local/share/kicad/template"),
                Path("/var/lib/flatpak/app/org.kicad.KiCad/current/active/files/share/kicad/template")]
    return out


def _template(series, kind_file, dirs):
    """KiCad's own template table for `series`, or None. A template of another KiCad version (its rows name
    ${KICADn_SYMBOL_DIR} of another n) is not used: that KiCad would not find its libraries."""
    major = _major(series)
    for d in dirs:
        f = Path(d) / kind_file
        if f.is_file():
            text = f.read_text(encoding="utf-8", errors="replace")
            other = {int(n) for n in re.findall(r"\$\{KICAD(\d+)_", text)}
            if not other or other == {major}:
                return text
    return None


def _rows(text):
    from .kicad_dblib import _row_spans
    out = []
    for s, e in _row_spans(text):
        node = sexpr.parse(text[s:e])
        if isinstance(node, list) and node and node[0] == "lib":
            val = lambda k: str(sexpr.first(node, k)[1]) if len(sexpr.first(node, k) or []) > 1 else ""
            out.append((s, e, val("name"), val("type"), val("uri")))
    return out


def _descr(text, s, e):
    node = sexpr.parse(text[s:e])
    d = sexpr.first(node, "descr") or []
    return str(d[1]) if len(d) > 1 else ""


def ours(text, s, e, uri, our_uri, same_place=None):
    """A library-table row of this library: ecadlib wrote it (its description, or the very path it would write), or it
    was added by hand and points at this library's very file or folder (same_place(uri) -> bool).
    Only such a row may be replaced or removed, never a person's own library that has the name: a row that points
    somewhere else is theirs, also when the file there has the same name (/home/me/own/mylib.kicad_sym)."""
    return (uri == our_uri or _descr(text, s, e).startswith("ecadlib library")
            or bool(same_place and same_place(uri)))


def _same_place(target, variables):
    """-> f(uri): does a row's uri (its ${VARIABLES} filled in from KiCad's path variables) name `target` itself?"""
    def norm(path):
        return os.path.normcase(os.path.normpath(str(path).replace("\\", "/")))

    def same(uri):
        missing = []
        text = re.sub(r"\$\{([^}]*)\}", lambda m: str(variables[m.group(1)]) if m.group(1) in variables
                      else missing.append(m.group(1)) or "", str(uri))
        if missing or not text:
            return False
        try:
            if Path(text).exists() and Path(target).exists():
                return os.path.samefile(text, target)
        except OSError:
            pass
        return norm(text) == norm(target)
    return same


def remove_row(text, nick, our_uri=None, same_place=None):
    """The table text without the row(s) named `nick` (each removed with its own line); with our_uri only the rows
    ecadlib wrote (ours), so an uninstall never takes a person's own library of that name."""
    for s, e, name, _, uri in reversed(_rows(text)):
        if name == nick and (our_uri is None or ours(text, s, e, uri, our_uri, same_place)):
            while s > 0 and text[s - 1] in " \t":
                s -= 1
            if text[e:e + 1] == "\n":
                e += 1
            text = text[:s] + text[e:]
    return text


def _common(folder):
    p = Path(folder) / "kicad_common.json"
    if not p.is_file():
        return p, {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ValueError(f"{p} is not valid JSON ({e}); fix or delete it in KiCad first") from e
    if not isinstance(data, dict):
        raise ValueError(f"{p} is not a KiCad settings file")
    return p, data


BACKUPS_KEPT = 5              # numbered copies kept besides the first (*.ecadlib-bak, never replaced)


def _backup(p):
    """A copy of `p` as it is now, before ecadlib changes it -> the copy's path. The first one (<name>.ecadlib-bak:
    the file as it was before ecadlib ever touched it) is never written over; later ones are numbered
    (<name>.ecadlib-bak-2, -3, ...), the newest BACKUPS_KEPT of them kept. No new copy when one already holds
    these very bytes."""
    p = Path(p)
    bak, numbered, same = _backup_target(p)
    if same:
        return bak
    first = p.with_name(p.name + ".ecadlib-bak")
    shutil.copy2(p, bak)
    if bak != first:
        numbered[max(numbered, default=1) + 1] = bak
        for n in sorted(numbered)[:-BACKUPS_KEPT]:
            numbered[n].unlink(missing_ok=True)
    return bak


def _backup_target(p):
    """(the copy _backup keeps of `p`, {n: numbered copies}, True when that copy already holds p's bytes): the path a
    dry run names as the backup it would make."""
    p = Path(p)
    first = p.with_name(p.name + ".ecadlib-bak")
    numbered = {}
    for f in p.parent.glob(p.name + ".ecadlib-bak-*"):
        n = f.name[len(p.name + ".ecadlib-bak-"):]
        if n.isdigit():
            numbered[int(n)] = f
    data = p.read_bytes()
    for f in [first] + [numbered[n] for n in sorted(numbered)]:
        if f.is_file() and f.read_bytes() == data:
            return f, numbered, True
    return (first if not first.exists() else p.with_name(f"{p.name}.ecadlib-bak-{max(numbered, default=1) + 1}"),
            numbered, False)


def var_values(var, kicad=None, environ=None, home=None, platform=None):
    """{series: folder} the path variable `var` has in each KiCad version's settings (kicad_common.json) now; a
    version without it, or with settings that cannot be read, is left out."""
    out = {}
    for series, d in config_dirs(kicad, environ, home, platform):
        try:
            env = _common(d)[1].get("environment")
        except (ValueError, OSError):
            continue
        vs = env.get("vars") if isinstance(env, dict) else None
        if isinstance(vs, dict) and isinstance(vs.get(var), str) and vs[var]:
            out[series] = vs[var]
    return out


def _write(p, text, dry_run, backups, rep=None):
    """Write KiCad's file `p` (a copy of the old one kept first) unless it already says `text` -> changed. rep: the
    install's report, which records each file's planned content (rep["planned"]: {path: {sha256, new, backup}}, what
    the MCP tool shows the person); with rep["expect"] ({path: sha256}, what they said yes to) any other file or
    content is refused before it is written."""
    p = Path(p)
    if p.is_file() and p.read_text(encoding="utf-8") == text:
        return False
    if rep is not None:
        import hashlib
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        rep.setdefault("planned", {})[str(p)] = {"sha256": sha, "new": not p.is_file(),
                                                 "backup": str(_backup_target(p)[0]) if p.is_file() else None}
        if not dry_run and rep.get("expect") is not None and rep["expect"].get(str(p)) != sha:
            raise ValueError(f"{p} would get other content than the dry run showed: not written")
    if not dry_run:
        if p.is_file():
            backups.append(str(_backup(p)))
        p.parent.mkdir(parents=True, exist_ok=True)
        fsutil.write_text_atomic(p, text)
    return True


def library(lib_dir, name=None):
    """(folder, LIB) of an exported KiCad library; LIB from --name or the folder's only .kicad_sym."""
    d = Path(lib_dir).resolve()
    if not d.is_dir():
        raise ValueError(f"{lib_dir}: no such folder (pass the -o folder of `ecadlib kicad-export`)")
    if name:
        lib = name
    else:
        syms = sorted(p.name[:-len(".kicad_sym")] for p in d.glob("*.kicad_sym") if not p.name.endswith(".kicad7.kicad_sym"))
        if len(syms) != 1:
            raise ValueError(f"{d}: {'no' if not syms else len(syms)} .kicad_sym libraries here; pass --name LIB")
        lib = syms[0]
    if not (d / f"{lib}.kicad_sym").is_file() and not (d / f"{lib}.pretty").is_dir():
        raise ValueError(f"{d}: neither {lib}.kicad_sym nor {lib}.pretty is here")
    return d, lib


def held_parts(folder, lib):
    """(the names of the parts of an exported library that kicad-export left in it while they are held: exported
    before, or written with --include-held; the plan it came from), read from its kicad_export.json; ([], "") without one."""
    try:
        rep = json.loads((Path(folder) / "kicad_export.json").read_text(encoding="utf-8"))
        rec = (rep.get("libraries") or {}).get(lib) or (rep if rep.get("library") == lib else {})
        names = [p["part"] for p in (rec.get("kept") or []) + [p for p in rec.get("parts") or [] if p.get("held")]]
        return sorted(set(names)), str(rec.get("plan") or "")
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return [], ""


def model_paths(folder, lib):
    """{footprint: [model paths]} of the library's footprints."""
    out = {}
    for f in sorted((Path(folder) / f"{lib}.pretty").glob("*.kicad_mod")):
        out[f.stem] = re.findall(r'\(model\s+"((?:[^"\\]|\\.)*)"', f.read_text(encoding="utf-8", errors="replace"))
    return out


@_one_at_a_time
def install(lib_dir, name=None, kicad=None, var=None, dry_run=False, uninstall=False, environ=None, home=None,
            platform=None, templates=None, log=print, nick=None, expect=None):
    """Add (or with uninstall=True remove) the library's rows and path variable in each KiCad version's user files.
    nick: the name the rows give the library in KiCad (default LIB, the file name): the KiCad window's library is
    ecadlib.kicad_sym in every project, so each project's goes in as its own nickname (ecadlib_myboard).
    expect: {path: sha256} of KiCad's files, the writes a dry run planned (its "planned") and the person said yes to
    (the MCP tool kicad_install): unless a dry run now plans exactly those, nothing is written (ValueError).
    Returns {library, nick, folder, var, versions: {series: {status, changed, notes, entries, variable}}, warnings,
    backups, planned}."""
    if dry_run:
        return _install(lib_dir, name, kicad, var, True, uninstall, environ, home, platform, templates, log, nick, expect)
    with fsutil.computer_lock("kicad-install"):   # two libraries at once: each read KiCad's tables, the last one written won
        return _install(lib_dir, name, kicad, var, False, uninstall, environ, home, platform, templates, log, nick, expect)


def _install(lib_dir, name, kicad, var, dry_run, uninstall, environ, home, platform, templates, log, nick, expect):
    if expect is not None and not dry_run:
        pre = install(lib_dir, name, kicad, var, True, uninstall, environ, home, platform, templates,
                      lambda *a, **k: None, nick)
        if {p: v["sha256"] for p, v in pre["planned"].items()} != dict(expect):
            raise ValueError("KiCad's settings are not what the dry run showed (KiCad or someone changed them since): "
                             "nothing written; run the dry run again")
    folder, lib = library(lib_dir, name) if not uninstall or Path(lib_dir).is_dir() else (Path(lib_dir), name)
    if not lib:
        raise ValueError("--uninstall of a folder that is gone needs --name LIB")
    nick = nick or lib
    if not re.fullmatch(r"[^\s:\"()]+", nick):
        raise ValueError(f"{nick!r} cannot name a KiCad library (no spaces, ':', quotes or brackets)")
    var = check_var(var or own_var(nick, folder, kicad, environ, home, platform))
    rep = {"library": lib, "nick": nick, "folder": str(folder), "var": var, "versions": {}, "warnings": [], "backups": [],
           "planned": {}, "expect": dict(expect) if expect is not None else None}
    dirs = config_dirs(kicad, environ, home, platform)
    if not dirs:
        rep["warnings"].append("no KiCad settings folder found (KiCad 7 or newer, started at least once); "
                               "start KiCad once, or pass --kicad 9.0")
    root = folder.as_posix()
    for series, d in dirs:
        v = rep["versions"][series] = {"folder": str(d), "status": "", "changed": [], "notes": [], "entries": []}
        if _major(series) < MIN_MAJOR:
            v["status"] = f"skipped: KiCad {series} is older than KiCad {MIN_MAJOR}"
            continue
        try:
            _one(series, Path(d), lib, folder, root, var, v, rep, dry_run, uninstall, environ, platform, templates, nick)
        except ValueError as e:
            v["status"] = f"not changed: {e}"
    if not uninstall and folder.is_dir():
        held, plan = held_parts(folder, lib)
        if held:                               # held now, but in the library KiCad gets: said, as kicad-export says it
            from .cliutil import shell_word
            rep["warnings"].append(f"held now, but still in this library from before: {', '.join(held)}. `ecadlib review"
                                   f"{' ' + shell_word(plan) if plan else ''}` says why each is held and releases it; to "
                                   f"take them out, delete {lib}.kicad_sym here and run kicad-export again")
        paths = [m for ms in model_paths(folder, lib).values() for m in ms]
        if any(m.startswith("${KIPRJMOD}") for m in paths):
            rep["warnings"].append(f"the footprints' 3D models point at ${{KIPRJMOD}}/..., which only resolves inside the "
                                   f"export folder's own project: re-export with `ecadlib kicad-export ... --install` "
                                   f"(or --models-var {var}) so they use ${{{var}}}")
        others = {m.group(1) for m in (re.match(r"\$\{(ECADLIB_DIR_\w+)\}/", p) for p in paths) if m} - {var}
        if others:                             # exported for another variable: KiCad would look in another library's folder
            rep["warnings"].append(f"the footprints' 3D models point at ${{{'}, ${'.join(sorted(others))}}}/..., and this library's "
                                   f"folder is {var}: re-export with `ecadlib kicad-export ... --install` (or --models-var {var})")
    rep.pop("expect", None)
    for line in format_result(rep, dry_run):
        log(line)
    return rep


def _one(series, d, lib, folder, root, var, v, rep, dry_run, uninstall, environ, platform, templates, nick=None):
    nick = nick or lib
    major = _major(series)
    sym_file = f"{lib}.kicad_sym"
    if not uninstall and major < 8 and (folder / sym_file).is_file():
        from .kicad_pcm import symbol_kicad7
        k7 = folder / f"{lib}.kicad7.kicad_sym"
        text7 = symbol_kicad7((folder / sym_file).read_text(encoding="utf-8"))
        if not (k7.is_file() and k7.read_text(encoding="utf-8") == text7):
            if not dry_run:
                fsutil.write_text_atomic(k7, text7)
            v["changed"].append(str(k7))
        v["notes"].append(f"KiCad {series} reads the KiCad 7 copy {k7.name} (KiCad 7 cannot read the KiCad 8 format)")
        sym_file = k7.name
    fp_dir = f"{lib}.pretty"
    if not uninstall and major < 8 and (folder / fp_dir).is_dir():
        # KiCad 7 refuses a footprint newer than its own format, as it does the symbol library: a KiCad 7 copy of the
        # footprints too (kicad_pcm's converter, the one `kicad-pcm --kicad 7` packages), kept in step with the library
        from .kicad_pcm import footprint_kicad7
        k7 = folder / f"{lib}.kicad7.pretty"
        want = {f.name: footprint_kicad7(f.read_text(encoding="utf-8")) for f in sorted((folder / fp_dir).glob("*.kicad_mod"))}
        stale = [f for f in (sorted(k7.glob("*.kicad_mod")) if k7.is_dir() else []) if f.name not in want]
        diff = [n for n, text in want.items() if not ((k7 / n).is_file() and (k7 / n).read_text(encoding="utf-8") == text)]
        if diff or stale or not k7.is_dir():
            if not dry_run:
                k7.mkdir(exist_ok=True)
                for n in diff:
                    fsutil.write_text_atomic(k7 / n, want[n])
                for f in stale:
                    f.unlink()
            v["changed"].append(str(k7))
        v["notes"].append(f"KiCad {series} reads the KiCad 7 copy of the footprints, {k7.name} (KiCad 7 cannot read the "
                          "KiCad 8 format); run the install again after each export to bring the copy up to date")
        fp_dir = k7.name
    uris = {"sym": f"${{{var}}}/{sym_file}", "fp": f"${{{var}}}/{fp_dir}"}
    files = {"sym": folder / sym_file, "fp": folder / fp_dir}
    if uninstall:                  # either copy's row is this library's (the KiCad 7 copies stay in the folder)
        files = {"sym": folder / f"{lib}.kicad_sym", "fp": folder / f"{lib}.pretty"}
    have = {"sym": (folder / sym_file).is_file() or uninstall, "fp": (folder / fp_dir).is_dir() or uninstall}
    common_p, common = _common(d)
    if not isinstance(common.get("environment", {}), dict):      # before any table is written: nothing half done
        raise ValueError(f"{common_p}: unexpected 'environment' setting; set {var} in Configure Paths by hand")
    env_vars = (common.get("environment") or {}).get("vars") if isinstance(common.get("environment"), dict) else None
    variables = {**{k: v_ for k, v_ in (os.environ if environ is None else environ).items()},
                 **(env_vars if isinstance(env_vars, dict) else {})}
    texts = {}
    for kind, fname, table in TABLES:
        p = d / fname
        if p.is_file():
            text = p.read_text(encoding="utf-8").lstrip("﻿")
            t = sexpr.parse(text)
            if not t or t[0] != table:
                raise ValueError(f"{p} is not a {fname}")
        elif uninstall:
            continue
        else:
            text = _template(series, fname, template_dirs(series, environ, platform) if templates is None else templates)
            if text is None:
                raise ValueError(f"KiCad {series} has no {fname} yet: start KiCad {series} once (let it copy its "
                                 f"default library table), then run this again")
            v["notes"].append(f"{fname} set up from KiCad {series}'s template (KiCad's own libraries)")
        texts[kind] = (p, text, table)
    todo, moved = [], []
    for kind, (p, text, table) in texts.items():     # every table checked before any is written: a row of the
        same = _same_place(files[kind], variables)   # person's own in one table leaves the other as it was too
        if uninstall:
            new = remove_row(text, nick, uris[kind], same)
        elif not have[kind]:
            continue
        else:
            for s0, e0, name, typ, uri in _rows(text):
                if name == nick and typ.casefold() != "kicad":
                    raise ValueError(f"{p.name} already has a library {nick!r} of type {typ} ({uri}); pass another --name")
                if name == nick and not ours(text, s0, e0, uri, uris[kind], same):
                    raise ValueError(f"{p.name} already has your own library {nick!r}, which points somewhere else "
                                     f"({uri}); ecadlib does not replace it. Install this library under another name "
                                     f"(--nick), or rename or remove that row in KiCad first")
                if name == nick and uri != uris[kind]:
                    moved.append(f"KiCad {series} {p.name}: the {nick!r} row pointed at {uri}; it now points "
                                 f"at {uris[kind]}")
            new = _set_row(text, table, nick, uris[kind], f"ecadlib library ({root})")
        todo.append((p, new, kind, any(r[2] == nick for r in _rows(text))))
    others = sorted({n for _, new, _, _ in todo for n in users_of(var, new, nick)})
    if others and not uninstall and variables.get(var) and not _same_folder(variables[var], folder):
        raise ValueError(f"the path variable {var} is the folder of your {' and '.join(others)} library ({variables[var]}): "
                         "pointing it here would break that one. Install this library with another --var (and export it "
                         "with --models-var of the same name)")
    rep["warnings"] += moved
    for p, new, kind, had in todo:
        if _write(p, new, dry_run, rep["backups"], rep):
            v["changed"].append(str(p))
            v["entries"].append({"table": str(p), "name": nick, "uri": uris[kind],
                                 "change": "remove" if uninstall else "update" if had else "add"})
    vars_ = common.setdefault("environment", {})
    if not isinstance(vars_, dict):
        raise ValueError(f"{common_p}: unexpected 'environment' setting; set {var} in Configure Paths by hand")
    vs = vars_.get("vars") if isinstance(vars_.get("vars"), dict) else {}
    if uninstall:
        changed = not others and vs.pop(var, None) is not None      # (another library's rows still start from it: it stays)
    else:
        changed = vs.get(var) != root
        if changed and vs.get(var):            # said, never silent: what used the library there now gets this one
            rep["warnings"].append(f"KiCad {series}: {var} pointed at {vs[var]}; it now points at {root}. A project "
                                   f"that used the {nick} library from the old folder now gets this one")
        vs[var] = root
    vars_["vars"] = vs
    if changed and (common_p.is_file() or not uninstall):
        _write(common_p, json.dumps(common, indent=2) + "\n", dry_run, rep["backups"], rep)
        v["changed"].append(str(common_p))
        v["variable"] = {"file": str(common_p), "name": var, "value": None if uninstall else root}
    v["status"] = ("removed" if uninstall else "installed") if v["changed"] else ("not there" if uninstall else "already installed")


# ------------------------------------------------------------------ the schematic editor
HOOKS = (("ecadlib: check BOM", "check-bom", "check"),         # (the dialog's name, the kicad-menu action, helper's word)
         ("ecadlib: fill library", "fill", "fill"))
HOOK_FILE = "ecadlib_bom.py"
HOOK_SCRIPT = '''"""
    @package
    ecadlib in the schematic editor.
    ecadlib: check BOM - which parts the project's ecadlib library already has (a report opens in the browser).
    ecadlib: fill library - builds the missing parts into the project's ecadlib library and lists it in the
    project's library tables.
    Written by the ecadlib setup page (or ecadlib kicad-menu add-to-schematic).
"""
# Runs ecadlib (the command in ecadlib_cmd.json next to this file) on the netlist KiCad wrote: check|fill NETLIST.xml.
# Started with python -I and run without the PYTHONHOME / PYTHONPATH KiCad sets for its own Python (on Linux they
# put the system's older numpy / pandas ahead of ecadlib's).
import json, os, subprocess, sys

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ecadlib_cmd.json"), encoding="utf-8") as f:
    saved = json.load(f)
env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
if saved.get("pythonpath"):
    env["PYTHONPATH"] = saved["pythonpath"]
action = {"check": "check-bom", "fill": "fill"}[sys.argv[1]]
if not os.path.isabs(saved["command"][0]):      # a bare or relative name would be looked for in the project's folder
    sys.exit("ecadlib_cmd.json: the command must start with a full path. Press Add to KiCad on ecadlib's setup page again.")
# Run from this file's folder, not KiCad's current one (the open project's, which may have come from someone else):
# `python -m ecadlib` imports from the folder it starts in before anywhere else.
args = sys.argv[2:]
if args and not args[0].startswith("-"):
    args[0] = os.path.abspath(args[0])
sys.exit(subprocess.call(saved["command"] + ["kicad-menu", action] + args, env=env,
                         cwd=os.path.dirname(os.path.abspath(__file__))))
'''


def command_record(command, environ=None):
    """ecadlib_cmd.json: the command that runs this ecadlib, and the PYTHONPATH it was started with (a source
    checkout needs it; KiCad's own is dropped when KiCad starts ecadlib)."""
    from .userconfig import child_pythonpath
    pp = child_pythonpath(environ)
    return {"command": list(command), **({"pythonpath": pp} if pp else {})}


def command_line(argv, nt=None):
    """argv -> one command line for KiCad's BOM dialog (it runs the line as typed): words with spaces quoted."""
    nt = os.name == "nt" if nt is None else nt
    q = (lambda w: f'"{w}"' if (not w or re.search(r"[\s&()^]", w)) else w) if nt else shlex.quote
    return " ".join(q(str(w)) for w in argv)


@_one_at_a_time
def schematic_hooks(command, kicad=None, remove=False, environ=None, home=None, platform=None, nt=None, log=print):
    """The ecadlib entries in each KiCad version's schematic editor, Tools > Generate Legacy Bill of Materials...
    (eeschema.json bom.plugins: name, path, command): "ecadlib: check BOM" and "ecadlib: fill library", each the
    command line `PYTHON -I .../ecadlib_bom.py check|fill "%I" [--kicad N]` (%I: the netlist KiCad writes; the
    helper starts `command kicad-menu check-bom|fill` without KiCad's PYTHONPATH), or a packaged ecadlib.exe's
    `command kicad-menu ...` itself. Other entries are kept; ours are replaced, or taken out with remove=True. The
    helper ecadlib_bom.py and ecadlib_cmd.json go next to the settings (KiCad lists only entries whose file exists). -> {series: "added" | "already there" | "removed" | ...}."""
    out = {}
    for series, d in config_dirs(kicad, environ, home, platform):
        d = Path(d)
        p = d / "eeschema.json"
        if not d.is_dir():
            out[series] = f"not changed: KiCad {series} has no settings yet (start it once, then do this again)"
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
            if not isinstance(data, dict):
                raise ValueError("not a settings file")
        except ValueError as e:
            out[series] = f"not changed: {p} is not valid JSON ({e}); fix or delete it in KiCad first"
            continue
        bom = data.get("bom") if isinstance(data.get("bom"), dict) else {}
        plugins = [x for x in (bom.get("plugins") if isinstance(bom.get("plugins"), list) else [])
                   if not (isinstance(x, dict) and str(x.get("name", "")).startswith("ecadlib:"))]
        if not remove:
            helper = d / HOOK_FILE
            ver = f" --kicad {_major(series)}" if _major(series) < 8 else ""
            # the command runs the helper with ecadlib's own Python (isolated, -I), which starts ecadlib without
            # KiCad's PYTHONPATH; a packaged ecadlib.exe is started as it is. "%I" quoted, as KiCad's own entries.
            py = list(command[:1]) if len(command) > 1 else None        # (the .exe is a command of one word)
            plugins += [{"name": name, "path": helper.as_posix(),
                         "command": (command_line(py + ["-I", helper.as_posix(), short], nt) if py else
                                     command_line(list(command) + ["kicad-menu", action], nt)) + ' "%I"' + ver}
                        for name, action, short in HOOKS]
        bom["plugins"] = plugins
        data["bom"] = bom
        text = json.dumps(data, indent=2) + "\n"
        old = p.read_text(encoding="utf-8") if p.is_file() else None
        if remove:
            if old is None or text == old:
                out[series] = "not there"
                continue
        changed = _write(p, text, False, [])
        if not remove:
            fsutil.write_text_atomic(d / HOOK_FILE, HOOK_SCRIPT)
            (d / "ecadlib_cmd.json").write_text(json.dumps(command_record(command), indent=2) + "\n", encoding="utf-8")
        else:
            for f in (HOOK_FILE, "ecadlib_cmd.json"):
                (d / f).unlink(missing_ok=True)
        out[series] = ("removed" if remove else "added") if changed else "already there"
    for series, st in out.items():
        log(f"  KiCad {series:<5} schematic editor: {st}")
    if not out:
        log("  no KiCad settings folder found (start KiCad once)")
    return out


# ------------------------------------------------------------------ the button through KiCad's plugin system (9+)
API_MIN_MAJOR = 9            # KiCad's plugin system (the KiCad API) and its toolbar buttons: KiCad 9 and newer
SWIG_LAST_MAJOR = 10         # the PCB editor's older Python plugins (kicad_action_plugin.py) load up to KiCad 10
API_PLUGIN_DIR = "ecadlib"
API_PLUGIN_ID = "org.ecadlib.kicad"
API_FILES = ("plugin.json", "requirements.txt", "ecadlib_kicad.py", "ecadlib_kicad.sh", "ecadlib_window.py",
             "ecadlib_cmd.json", "ecadlib.png", "ecadlib@2x.png")
# Linux: KiCad starts a launcher (runtime "exec") instead of making a virtual environment ("python"): Debian and Ubuntu
# leave out the python3-venv / pip a virtual environment needs, and KiCad then never shows the button (checked in
# KiCad 10.0.8). The launcher runs the Python KiCad is set to use, which has wxPython (KiCad's packages need it); it
# is the one set when ecadlib was added: after changing Preferences > Plugins > Python interpreter, add it again.
LAUNCHER = """#!/bin/sh
# ecadlib's button in KiCad (Linux): opens the ecadlib window with the Python KiCad uses. Written by ecadlib.
exec {python} "$(dirname "$0")/ecadlib_kicad.py" "$@"
"""


def documents_dir(series, config_dir=None, environ=None, home=None, platform=None):
    """KiCad `series`' per-user documents folder, where its plugins/ folder is (KiCad's PATHS::getUserDocumentPath):
    $KICAD_DOCUMENTS_HOME/kicad|KiCad/N.0 when set; the Flatpak's ~/.var/app/org.kicad.KiCad/data/kicad/N.0 for a
    Flatpak settings folder; else Documents/KiCad/N.0 (Windows, macOS) or ~/.local/share/kicad/N.0 (Linux)."""
    from . import detect
    environ = os.environ if environ is None else environ
    p = _platform(platform)
    if environ.get("KICAD_DOCUMENTS_HOME"):
        return Path(environ["KICAD_DOCUMENTS_HOME"]) / ("kicad" if p == "linux" else "KiCad") / series
    parts = Path(config_dir).parts if config_dir else ()
    if "org.kicad.KiCad" in parts:
        i = parts.index("org.kicad.KiCad")
        return Path(*parts[:i + 1]) / "data" / "kicad" / series
    return detect.kicad_user_dir(series, home=home, environ=environ, platform=p)


def api_plugin_json(series, platform=None):
    """plugin.json for KiCad `series` (KiCad's api.v1 schema): one action, the ecadlib button, in the schematic
    editor; in the PCB editor too from KiCad 11, which no longer loads the PCB editor's older plugin (up to KiCad 10
    that one has the button there, and places footprints). Linux: the launcher (LAUNCHER), else KiCad's Python."""
    scopes = ["schematic"] + (["pcb"] if _major(series) > SWIG_LAST_MAJOR else [])
    linux = _platform(platform) == "linux"
    return {"$schema": "https://go.kicad.org/api/schemas/v1", "identifier": API_PLUGIN_ID, "name": "ecadlib",
            "description": "ecadlib: check the project BOM against its library, fill the library, add a part from "
                           "its MPN, use the library in every project",
            "runtime": {"type": "exec" if linux else "python"},
            "actions": [{"identifier": "window", "name": "ecadlib",
                         "description": "ecadlib: check BOM, fill the library, add a part from its MPN",
                         "show-button": True, "scopes": scopes,
                         "entrypoint": "ecadlib_kicad.sh" if linux else "ecadlib_kicad.py",
                         "icons-light": ["ecadlib.png", "ecadlib@2x.png"],
                         "icons-dark": ["ecadlib.png", "ecadlib@2x.png"]}]}


def kicad_python(folder):
    """The Python KiCad `folder`'s settings use for plugins (Preferences > Plugins > Python interpreter), else the
    system's /usr/bin/python3 (KiCad's Linux packages put wxPython there), else python3 on PATH."""
    try:
        api = _common(folder)[1].get("api")
    except ValueError:
        api = None
    py = api.get("interpreter_path") if isinstance(api, dict) else None
    if isinstance(py, str) and py and os.path.isfile(py):
        return py
    return "/usr/bin/python3" if os.path.isfile("/usr/bin/python3") else "python3"


def _enable_api(folder):
    """Preferences > Plugins > Enable KiCad API, in kicad_common.json (other settings kept). -> True when it was off."""
    p, data = _common(folder)
    api = data.get("api") if isinstance(data.get("api"), dict) else {}
    if api.get("enable_server") is True:
        return False
    api["enable_server"] = True
    data["api"] = api
    fsutil.write_text_atomic(p, json.dumps(data, indent=2) + "\n")
    return True


@_one_at_a_time
def api_plugin(command, kicad=None, remove=False, environ=None, home=None, platform=None, log=print):
    """The ecadlib button in each KiCad 9+ version, through KiCad's plugin system: plugins/ecadlib/ in KiCad's
    documents folder (plugin.json, the starter ecadlib_kicad.py, the window ecadlib_window.py, ecadlib_cmd.json,
    icons, an empty requirements.txt), and Preferences > Plugins > Enable KiCad API turned on (KiCad shows plugin
    buttons only with it on). remove=True takes the folder out again and leaves the API setting as it is (other
    plugins may use it). Older KiCad versions are left alone. -> {series: "added" | "already there" | "removed" | ...}"""
    assets = Path(__file__).with_name("assets")
    out = {}
    for series, conf in config_dirs(kicad, environ, home, platform):
        if _major(series) < API_MIN_MAJOR:
            continue
        d = documents_dir(series, conf, environ, home, platform) / "plugins" / API_PLUGIN_DIR
        if remove:
            if not d.is_dir():
                out[series] = "not there"
                continue
            for f in API_FILES:                          # only our files: anything else someone put there stays
                (d / f).unlink(missing_ok=True)
            shutil.rmtree(d / "__pycache__", ignore_errors=True)
            try:
                d.rmdir()
            except OSError:
                pass
            out[series] = "removed"
            continue
        if not Path(conf).is_dir():
            out[series] = f"not changed: KiCad {series} has no settings yet (start it once, then do this again)"
            continue
        if "org.kicad.KiCad" in Path(conf).parts:
            # KiCad's Flatpak starts plugins inside its sandbox, where the ecadlib command on this computer is not
            out[series] = "not changed: the Flatpak KiCad cannot start ecadlib from its sandbox (use the PCB editor's button)"
            continue
        try:
            api_on = _enable_api(conf)
        except ValueError as e:
            out[series] = f"not changed: {e}"
            continue
        from .kicad_menu import icon_png
        linux = _platform(platform) == "linux"
        files = {"plugin.json": json.dumps(api_plugin_json(series, platform), indent=2) + "\n",
                 "requirements.txt": "# ecadlib's KiCad button needs nothing from pip: it runs the ecadlib command "
                                     "saved in ecadlib_cmd.json\n",
                 "ecadlib_kicad.py": (assets / "kicad_api_plugin.py").read_text(encoding="utf-8"),
                 "ecadlib_window.py": (assets / "kicad_action_plugin.py").read_text(encoding="utf-8"),
                 "ecadlib_cmd.json": json.dumps(command_record(command), indent=2) + "\n"}
        if linux:
            files["ecadlib_kicad.sh"] = LAUNCHER.format(python=shlex.quote(kicad_python(conf)))
        d.mkdir(parents=True, exist_ok=True)
        changed = api_on
        for name, text in files.items():
            if not (d / name).is_file() or (d / name).read_text(encoding="utf-8") != text:
                fsutil.write_text_atomic(d / name, text)
                changed = True
        if linux:
            sh = d / "ecadlib_kicad.sh"
            # KiCad starts only an executable file; a Windows disk has no execute bits to set or read
            if os.name != "nt" and sh.stat().st_mode & 0o111 != 0o111:
                sh.chmod(0o755)
                changed = True
        else:
            (d / "ecadlib_kicad.sh").unlink(missing_ok=True)
        for name, size in (("ecadlib.png", 24), ("ecadlib@2x.png", 48)):
            png = icon_png(size)
            if not (d / name).is_file() or (d / name).read_bytes() != png:
                fsutil.write_bytes_atomic(d / name, png)
                changed = True
        out[series] = ("added" if changed else "already there") + (" (turned on Enable KiCad API)" if api_on else "")
    for series, st in out.items():
        log(f"  KiCad {series:<5} ecadlib button (schematic editor{', PCB editor' if _major(series) > SWIG_LAST_MAJOR else ''}): {st}")
    return out


def _set_row(text, table, nick, uri, descr):
    """The table with exactly one KiCad row `nick` -> uri, in place of an existing one, else appended."""
    row = (f'(lib (name {sexpr.quote(nick)})(type "KiCad")(uri {sexpr.quote(uri)})(options "")'
           f'(descr {sexpr.quote(descr)}))')
    rows = [r for r in _rows(text) if r[2] == nick]
    if rows:
        s, e = rows[0][0], rows[0][1]
        old = text[s:e]
        same = (sexpr.first(sexpr.parse(old), "uri") or [None, None])[1] == uri
        text = remove_row(text[:s] + "\x00ECADLIB_ROW\x00" + text[e:], nick).replace("\x00ECADLIB_ROW\x00", old if same else row)
    else:
        body = text.rstrip()
        if not body.endswith(")"):
            raise ValueError(f"unexpected {table} layout; add this row by hand: {row}")
        text = body[:-1].rstrip() + "\n\t" + row + "\n)\n"
    t = sexpr.parse(text)
    names = [str(sexpr.first(l, "name")[1]) for l in sexpr.find(t, "lib") if sexpr.first(l, "name")]
    if names.count(nick) != 1:
        raise ValueError(f"could not set the {nick} row (unexpected layout); add it by hand: {row}")
    return text


def format_result(rep, dry_run=False):
    lines = []
    for series, v in rep["versions"].items():
        lines.append(f"  KiCad {series:<5} {v['status']}{'  (dry run: nothing written)' if dry_run and v['changed'] else ''}")
        for n in v["notes"]:
            lines.append(f"              {n}")
    for w in rep["warnings"]:
        lines.append(f"  warning: {w}")
    changed = [v for v in rep["versions"].values() if v["status"] in ("installed", "removed")]   # not a version
    if changed and not dry_run:                      # stopped part way ("not changed: ..." after the KiCad 7 copy)
        if all(v["status"] == "removed" for v in changed):
            lines.append(f"  {rep['var']} and the {rep.get('nick') or rep['library']} rows removed; restart KiCad (all its windows)")
        else:
            lines.append(f"  {rep['var']} = {rep['folder']}; restart KiCad (all its windows) to see {rep.get('nick') or rep['library']}")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ecadlib kicad-install", description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("dir", help="the folder `ecadlib kicad-export -o` wrote")
    ap.add_argument("--name", help="the library name (default: the folder's only .kicad_sym)")
    ap.add_argument("--kicad", help="only this KiCad version (9.0, 10.0, ...); default every version found")
    ap.add_argument("--nick", help="the library's name in KiCad's tables (default: --name)")
    ap.add_argument("--var", help="the path variable (default ECADLIB_DIR_<NICK>)")
    ap.add_argument("--dry-run", action="store_true", help="say what would change, write nothing")
    ap.add_argument("--uninstall", action="store_true", help="remove the rows and the variable again")
    a = ap.parse_args(argv)
    try:
        rep = install(a.dir, a.name, a.kicad, a.var, a.dry_run, a.uninstall, nick=a.nick)
    except ValueError as e:
        print(f"ecadlib kicad-install: {e}", file=sys.stderr)
        return 2
    return 1 if rep["versions"] and all(v["status"].startswith("not changed") for v in rep["versions"].values()) \
        or not rep["versions"] else 0


if __name__ == "__main__":
    sys.exit(main())
