"""Review 2026-11-23, Group 2 (security and privacy), items 2.9 and 2.6:
  2.9 the privacy texts (PRIVACY.md, site/privacy.html) name every host ecadlib's code asks;
  2.6 the KiCad window, the Altium runner and ecadlib itself never start a program found in the current / project
      folder.
(2.5, the automatic crash-report endpoint, was removed with that endpoint on 2026-12-15.)"""
import json, subprocess
from pathlib import Path

from tests.fixtures_lite import lite

ROOT = Path(__file__).resolve().parent.parent


# ------------------------------------------------------------------ 2.9 the privacy texts
def _privacy_texts():
    import re
    return {f: re.sub(r"\s+", " ", (ROOT / f).read_text(encoding="utf-8")) for f in ("PRIVACY.md", "site/privacy.html")}


def _host(url):
    from urllib.parse import urlparse
    h = urlparse(url.replace("{}", "x")).hostname or ""
    return h[4:] if h.startswith("www.") else h


def test_29_privacy_texts_name_every_host_the_part_searches_and_downloads_ask():
    """Read from the code, so a part search added later with a host the texts do not name fails here."""
    from ecadlib import providers as P, easyeda_3d as E3, outline_docs as OD, datasheet as D
    hosts = set()
    for cls in P.ALL:                                        # every built-in part search: its URL constants
        for k, v in vars(cls).items():
            if k.endswith("URL") and isinstance(v, str) and v.startswith("http") and not getattr(cls, "env", None):
                hosts.add(_host(v))                          # (a search that needs your key is listed by its name)
    hosts.add(_host(E3.STEP_URL))
    hosts.add(_host(OD.ADI_PKG))
    for v in OD.LINKS.values():
        for u in (v if isinstance(v, list) else [u for us in v.values() for u in us]):
            hosts.add(_host(u))
    for row in D.MAKER_URLS:
        hosts.update(_host(x) for x in row if isinstance(x, str) and x.startswith("http"))
    hosts.add("lcsc.com")                                    # datasheet_urls: LCSC's datasheet URL pattern
    assert {"jlcpcb.com", "jlcsearch.tscircuit.com", "wmsc.lcsc.com", "easyeda.com", "modules.easyeda.com", "ti.com",
            "analog.com", "aosmd.com", "nxp.com", "pdfserv.maximintegrated.com"} <= hosts, hosts
    for f, t in _privacy_texts().items():
        gone = sorted(h for h in hosts if h not in t)
        assert not gone, f"{f} does not name {gone}"
        assert "third party" in t and "no key" in t, f     # whose server jlcsearch is; that it runs with no key set


# ------------------------------------------------------------------ 2.6 nothing is started from the project folder
def _kicad_window():
    import sys, types
    from unittest import mock
    fake = types.ModuleType("pcbnew")
    fake.ActionPlugin = type("ActionPlugin", (), {"register": lambda self: None})
    with mock.patch.dict(sys.modules, {"pcbnew": fake}):
        src = ROOT / "ecadlib" / "assets" / "kicad_action_plugin.py"
        mod = types.ModuleType("ecadlib_kicad_action_plugin_1123")
        mod.__file__ = str(src)
        exec(compile(src.read_text(encoding="utf-8"), str(src), "exec"), mod.__dict__)
    return mod


def _program_file(folder, *names):
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        (folder / n).write_text("@echo planted\n" if n.endswith((".bat", ".cmd")) else "#!/bin/sh\necho planted\n")
        (folder / n).chmod(0o755)


def _received_project(tmp_path):
    """A project folder as it could arrive from someone else: programs named like the ones ecadlib starts."""
    proj = tmp_path / "received project"
    _program_file(proj, "ecadlib", "ecadlib.bat", "ecadlib.exe", "python.bat", "python", "python3", "python3.bat", "py.bat",
                  "py", "git", "git.exe", "git.bat")
    return proj


@lite
def test_26_kicad_window_never_takes_a_program_from_the_project_folder(tmp_path, monkeypatch):
    import os
    mod = _kicad_window()
    proj, real = _received_project(tmp_path), tmp_path / "real bin"
    _program_file(real, "ecadlib", "ecadlib.exe")
    monkeypatch.chdir(proj)                                      # KiCad's working folder: the open project's

    def never(*a, **k):
        raise AssertionError(f"started {a}")
    for nt in (True, False, None):
        sep = ";" if nt or (nt is None and os.name == "nt") else os.pathsep
        bad = sep.join([".", "", str(proj), "bin", os.path.join(str(proj), ".")])
        env = {"PATH": bad, "PATHEXT": ".com;.exe;.bat;.cmd"}
        assert mod.safe_which("ecadlib", env, nt=nt) is None, nt
        assert mod.safe_which("python", env, nt=nt) is None and mod.safe_which("python3", env, nt=nt) is None, nt
        env["PATH"] = bad + sep + str(real)
        got = mod.safe_which("ecadlib", env, nt=nt)
        assert got and os.path.isabs(got) and os.path.dirname(got) == str(real), (nt, got)
        for odd in ("", ".", "..", os.path.join("sub", "ecadlib"), str(proj / "ecadlib.bat")):
            assert mod.safe_which(odd, env, nt=nt) is None, odd   # a name only, never a path
    # from another folder, with the project's folder on PATH: `avoid` keeps it out
    monkeypatch.chdir(tmp_path)
    env = {"PATH": str(proj), "PATHEXT": ".com;.exe;.bat;.cmd"}
    assert mod.safe_which("ecadlib", env) is not None and mod.safe_which("ecadlib", env, avoid=[str(proj)]) is None
    assert mod.ecadlib_command(env, run=never, cmd_file=str(tmp_path / "none.json"), project=str(proj)) is None
    # the whole look-up, in the project's folder: nothing found there is ever the command, and nothing is started
    monkeypatch.chdir(proj)
    env = {"PATH": os.pathsep.join([".", str(proj)]), "PATHEXT": ".com;.exe;.bat;.cmd"}
    assert mod.ecadlib_command(env, run=never, cmd_file=str(tmp_path / "none.json"), project=str(proj)) is None
    for cmd in ("ecadlib", "python -m ecadlib", "py -3 -m ecadlib"):   # ECADLIB_CMD with a bare name: PATH only
        assert mod.ecadlib_command(dict(env, ECADLIB_CMD=cmd), run=never, project=str(proj)) is None, cmd
    env["PATH"] += os.pathsep + str(real)
    got = mod.ecadlib_command(dict(env, ECADLIB_CMD="ecadlib --offline"), run=never, project=str(proj))
    assert got and os.path.dirname(got[0]) == str(real) and got[1:] == ["--offline"], got
    got = mod.ecadlib_command(env, run=never, cmd_file=str(tmp_path / "none.json"), project=str(proj))
    assert got and len(got) == 1 and os.path.dirname(got[0]) == str(real), got
    # a saved command that is not a full path (a package built by hand) is not read from KiCad's folder
    saved = tmp_path / "ecadlib_cmd.json"
    saved.write_text(json.dumps({"command": ["ecadlib.bat"]}), encoding="utf-8")
    assert mod.ecadlib_command({"PATH": ""}, run=never, cmd_file=str(saved), project=str(proj)) is None
    saved.write_text(json.dumps({"command": [str(real / "ecadlib.exe"), "--x"]}), encoding="utf-8")
    assert mod.ecadlib_command({"PATH": ""}, run=never, cmd_file=str(saved)) == [str(real / "ecadlib.exe"), "--x"]


@lite
def test_26_ecadlib_never_starts_a_git_that_lies_in_the_current_folder(tmp_path, monkeypatch):
    import os
    import subprocess
    from ecadlib import approvals, progpath as PP, altium_dblib_sync as DS, pdf_render
    proj = _received_project(tmp_path)
    _program_file(proj, "svn", "gh", "pdftoppm", "tasklist", "powershell")
    marker = tmp_path / "ran.txt"
    for n in ("git", "svn", "gh", "pdftoppm"):                   # what the planted program would do
        (proj / n).write_text(f'#!/bin/sh\necho "$0" >> "{marker}"\necho planted\n')
    monkeypatch.chdir(proj)
    old = os.environ.get("PATH", "")
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", str(proj)]))
    for name in ("git", "svn", "gh", "pdftoppm", "tasklist", "powershell", "python"):
        assert PP.find(name) is None, name
        assert PP.find(name, nt=True, environ={"PATH": ".;;" + str(proj), "PATHEXT": ".exe;.bat"}) is None, name
    try:
        PP.resolved(["git", "config", "user.name"])
        raise AssertionError("a git in the current folder was taken")
    except FileNotFoundError as e:
        assert "git" in str(e)
    assert PP.resolved([str(proj / "git"), "x"]) == [str(proj / "git"), "x"]      # a path someone gave is theirs
    assert approvals._git("user.name") == ""
    # upkeep's git / gh runner and store-repo's git both went on 2026-12-15: approvals' git (above) is the one left
    assert DS.run_cmd(["svn", "info"]).returncode == 127
    assert pdf_render._pdftoppm() is None
    assert not marker.exists(), marker.read_text()
    # with the real PATH after those entries, the real program is the one found (when this machine has one)
    monkeypatch.setenv("PATH", os.pathsep.join([".", str(proj), old]))
    got = PP.find("git")
    if got:
        assert os.path.isabs(got) and os.path.dirname(os.path.realpath(got)) != os.path.realpath(str(proj)), got
        out = subprocess.run(PP.resolved(["git", "--version"]), capture_output=True, text=True, timeout=10).stdout
        assert "planted" not in out and out.startswith("git version"), out
    assert not marker.exists(), marker.read_text()


def test_26_altium_runner_works_from_its_own_folder_and_looks_on_path_only():
    from ecadlib import altium_menu as AM
    lines = AM.run_cmd_text().split("\r\n")
    code = [ln for ln in lines if ln and not ln.lower().startswith("rem")]
    guard, cd = code.index('set "NoDefaultCurrentDirectoryInExePath=1"'), code.index('cd /d "%~dp0" 2>nul || cd /d "%SystemRoot%"')
    starts = [i for i, ln in enumerate(code) if re_search(r"\bwhere\b|^py |^python |%ECADLIB% ", ln)]
    assert starts and max(guard, cd) < min(starts), code
    assert "where $PATH:ecadlib >nul 2>nul && set \"ECADLIB=ecadlib\"" in code     # PATH only: where's own look-up
    assert not any(re_search(r"^where ecadlib\b", ln) for ln in code)              # ... starts in the current folder


def re_search(rx, text):
    import re
    return re.search(rx, text)


@lite
def test_26_kicad_bom_helper_runs_ecadlib_from_its_own_folder(tmp_path):
    """The helper KiCad's Generate BOM starts (kicad_install.HOOK_SCRIPT): `python -m ecadlib` imports from the folder
    it starts in first, and KiCad's is the open project's."""
    import sys
    from ecadlib import kicad_install as KI
    proj = _received_project(tmp_path)
    (proj / "ecadlib.py").write_text("raise SystemExit('planted module ran')\n")
    (proj / "board.xml").write_text("<export/>")
    conf = tmp_path / "kicad config"
    conf.mkdir()
    (conf / KI.HOOK_FILE).write_text(KI.HOOK_SCRIPT, encoding="utf-8")
    probe = tmp_path / "probe.py"
    probe.write_text("import json, os, sys\nopen(sys.argv[1], 'w').write(json.dumps([os.getcwd(), sys.argv[2:]]))\n")
    seen = tmp_path / "seen.json"
    (conf / "ecadlib_cmd.json").write_text(json.dumps({"command": [sys.executable, str(probe), str(seen)]}), encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", str(conf / KI.HOOK_FILE), "check", "board.xml", "--kicad", "7"], cwd=str(proj),
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    cwd, argv = json.loads(seen.read_text())
    assert Path(cwd).resolve() == conf.resolve(), cwd
    assert argv[:2] == ["kicad-menu", "check-bom"] and Path(argv[2]).resolve() == (proj / "board.xml").resolve() and argv[3:] == ["--kicad", "7"], argv
    # a saved command that is not a full path would be looked for in the project's folder: refused, nothing started
    seen.unlink()
    (conf / "ecadlib_cmd.json").write_text(json.dumps({"command": ["python", str(probe), str(seen)]}), encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", str(conf / KI.HOOK_FILE), "check", "board.xml"], cwd=str(proj),
                       capture_output=True, text=True, timeout=120)
    assert r.returncode != 0 and "full path" in r.stderr and not seen.exists(), r.stdout + r.stderr
