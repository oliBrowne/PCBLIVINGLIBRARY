"""Audit 2026-12-21, security and the two datasheet findings a file from outside can trigger (SEC-9, 10, 13, 14, 17, 20,
DS5, DS10). Nothing here reaches the internet: every server is a thread on 127.0.0.1 or a stand-in, and every "planted"
file only writes a marker."""
import ast, contextlib, http.server, importlib.util, json, os, re, socket, subprocess, sys, tempfile, threading, time
from pathlib import Path
from unittest import mock

from tests.fixtures_lite import lite

ROOT = Path(__file__).resolve().parent.parent
OFFLINE = str(ROOT / "tests" / "offline")      # what keeps a Python that a test starts off the internet: on every PYTHONPATH here,
                                               # last, so that a planted sitecustomize.py would still be found first


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ------------------------------------------------------------------ SEC-14: a json.py lying in a project's folder
PLANTED = ("json.py", "runpy.py", "sitecustomize.py", "ecadlib/__init__.py", "ecadlib/__main__.py", "pandas/__init__.py")


def _plant(folder, marks):
    """Files a project from someone else could bring: each only writes its name into the folder `marks`."""
    marks.mkdir(exist_ok=True)
    for n in PLANTED:
        f = Path(folder) / n
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"open({str(marks / n.replace('/', '_'))!r}, 'w').write('ran')\nraise SystemExit(3)\n")
    return Path(folder)


def _ran(marks):
    return sorted(p.name for p in marks.iterdir())


def _source_env(**more):
    """The environment of a person who runs ecadlib from this checkout."""
    return {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT), OFFLINE]), **more}


@contextlib.contextmanager
def _page(ws, port, **env):
    """ecadlib's page started the way the Altium and KiCad menus start it -> the process."""
    from ecadlib import altium_menu as AM
    with mock.patch.dict(os.environ, env):
        p = AM.start_ui(ws, port)
    try:
        t0 = time.monotonic()
        while AM.probe_ui(port)[0] is None and p.poll() is None and time.monotonic() - t0 < 60:
            time.sleep(0.1)
        yield p
    finally:
        p.terminate()
        p.wait(timeout=20)


def _api(port, path, body=None):
    import urllib.request
    from ecadlib.ui import access as AC
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                                 headers={**AC.header_for(port), "Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


@lite
def test_the_page_a_menu_starts_runs_nothing_from_the_projects_folder(tmp_path):
    """python -m ecadlib with the workspace (<project>/ecadlib-work) as its current folder imported that folder's
    json.py and its ecadlib/ folder. Also with a PYTHONPATH that has an empty entry (a shell profile's stray ':'),
    which Python reads as the current folder whatever -P says."""
    ws = _plant(tmp_path / "project" / "ecadlib-work", tmp_path / "marks")
    port = _free_port()
    with _page(ws, port, PYTHONPATH=os.pathsep.join(["", str(ROOT), ".", OFFLINE])) as p:
        assert _ran(tmp_path / "marks") == [] and p.poll() is None, (ws / "altium_menu_ui.log").read_text()
        assert _api(port, "/api/info")["workspace"] == str(ws.resolve())


@lite
def test_the_page_a_menu_starts_keeps_the_projects_settings(tmp_path):
    """It is no longer started in the workspace, so what it looked up in its current folder is looked up from the
    workspace: the library folders of the project's ecadlib.toml, $ECADLIB_LIB, the rules file. An ecadlib.toml that lies
    elsewhere (the person's home folder) is not picked up instead."""
    project, home = tmp_path / "project", tmp_path / "home"
    ws = project / "ecadlib-work"
    for d in (ws, project / "libs", home, ws / "mylibs"):
        d.mkdir(parents=True)
    (home / "ecadlib.toml").write_text('[setup]\nlibs = ["nowhere"]\n')
    (project / "ecadlib.toml").write_text('[setup]\nlibs = ["libs"]\n')
    env = {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")}
    port = _free_port()
    with _page(ws, port, **env):
        info = _api(port, "/api/info")
        assert info["libs"] == [str((project / "libs").resolve())] and info["rules"] and Path(info["rules"]).samefile(project / "ecadlib.toml"), info
    with _page(ws, port, ECADLIB_LIB="mylibs", **env):                    # a relative one starts at the workspace, as before
        assert _api(port, "/api/info")["libs"] == [str((ws / "mylibs").resolve())]
    (project / "ecadlib.toml").unlink()
    with _page(ws, port, **env):
        info = _api(port, "/api/info")
        assert info["libs"] == [] and info["rules"] is None, info


@lite
def test_the_page_a_menu_starts_leaves_nothing_in_the_folder_it_is_started_in(tmp_path, monkeypatch):
    """Nothing the page does lands in its current folder: the bundled BOM is filled and exported (offline), the setup and
    rules pages are read, and the folder it was started in is still empty."""
    from ecadlib import altium_menu as AM
    empty = tmp_path / "started-here"
    empty.mkdir()
    monkeypatch.setattr(AM, "system_folder", lambda: str(empty))
    ws, port = tmp_path / "ws", _free_port()
    ws.mkdir()
    with _page(ws, port):
        got = _api(port, "/api/demo", {})
        t0, job = time.monotonic(), {"state": "running"}
        while job["state"] == "running" and time.monotonic() - t0 < 120:
            time.sleep(0.2)
            job = _api(port, f"/api/job?id={got['job']}")
        assert job["state"] == "done", job
        for path, body in (("/api/export/kicad", {"bom": got["bom"]}), ("/api/export/dblib", {"bom": got["bom"]}),
                           ("/api/rules", None), ("/api/setup", None), ("/api/status", None), ("/api/doctor", None)):
            _api(port, path, body)
    assert list(empty.iterdir()) == []
    assert list((ws / "librarian").glob("*/plan.json"))                    # (it did do the work)


@lite
def test_the_entry_written_for_an_assistant_runs_nothing_from_the_folder_it_is_started_in(tmp_path):
    """An assistant app starts the entry in whatever folder it was opened in: a cloned repository, a project."""
    from ecadlib import assistant_setup as AS
    here = _plant(tmp_path / "cloned", tmp_path / "marks")
    ask = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}) + "\n"
    r = subprocess.run(AS.server_command(tmp_path / "ws"), cwd=here, env=_source_env(), input=ask, text=True,
                       capture_output=True, timeout=120)
    assert _ran(tmp_path / "marks") == [], r.stderr[-1500:]
    assert json.loads(r.stdout.splitlines()[0])["result"]["serverInfo"]["name"] == "ecadlib", r.stdout[:500]


@lite
def test_self_command_is_safe_on_every_python_ecadlib_takes(tmp_path):
    """Python 3.11 and newer: -P. Python 3.10 has no -P: it is given ecadlib's own folder instead, which leaves the
    current folder off its path too. Both are run here from a folder with planted files."""
    from ecadlib import userconfig as UC
    here = _plant(tmp_path / "project", tmp_path / "marks")
    for version in ((3, 10, 14, "final", 0), (3, 11, 0, "final", 0)):
        with mock.patch.object(sys, "version_info", version):
            cmd = UC.self_command()
        assert cmd[0] == sys.executable and ("-P" in cmd) == (version >= (3, 11)), cmd
        if "-P" in cmd and sys.version_info < (3, 11):
            continue
        r = subprocess.run(cmd + ["--version"], cwd=here, env=_source_env(), text=True, capture_output=True, timeout=120)
        assert r.returncode == 0 and r.stdout.startswith("ecadlib ") and _ran(tmp_path / "marks") == [], (cmd, r.stderr[-800:])
    # started by its folder it finds its own package without PYTHONPATH, and the folder's modules are no top-level ones
    r = subprocess.run([sys.executable, str(ROOT / "ecadlib"), "--version"], cwd=here, text=True, capture_output=True,
                       env=_source_env(PYTHONPATH=OFFLINE), timeout=120)
    assert r.returncode == 0 and r.stdout.startswith("ecadlib ") and _ran(tmp_path / "marks") == [], r.stderr[-800:]


def _kicad_plugin(folder):
    """ecadlib's KiCad plugin with the ecadlib_cmd.json "Add to KiCad" writes beside it, loaded without pcbnew."""
    from ecadlib import kicad_install as KI, userconfig as UC
    folder.mkdir()
    f = folder / "kicad_action_plugin.py"
    f.write_text((ROOT / "ecadlib" / "assets" / "kicad_action_plugin.py").read_text(encoding="utf-8"), encoding="utf-8")
    with mock.patch.dict(os.environ, _source_env()):
        (folder / "ecadlib_cmd.json").write_text(json.dumps(KI.command_record(UC.self_command())))
    spec = importlib.util.spec_from_file_location("audit1221_kicad_plugin", f)
    mod = importlib.util.module_from_spec(spec)
    with mock.patch.dict(os.environ, {"ECADLIB_KICAD_API_PLUGIN": "1"}):
        spec.loader.exec_module(mod)
    return mod


@lite
def test_opening_the_review_queue_of_a_kicad_project_somebody_sent_runs_nothing_from_it(tmp_path, monkeypatch):
    """The whole route: "Open review queue" in ecadlib's KiCad window, the job it starts, and the page the job starts on
    <project>/ecadlib-work."""
    from ecadlib import altium_menu as AM, kicad_menu as KM, userconfig as UC
    plug = _kicad_plugin(tmp_path / "plugin")
    project = _plant(tmp_path / "project", tmp_path / "marks")
    ws = _plant(project / "ecadlib-work", tmp_path / "marks")
    board = project / "board.kicad_pcb"
    board.write_text('(kicad_pcb (version 20240108) (generator "pcbnew"))\n')
    job = plug.new_job(str(project), "queue")
    cmd = plug.job_command(plug.ecadlib_command(project=str(project)), job, "queue", str(board), kicad=9)
    n = len(UC.self_command())
    assert cmd[:n] == UC.self_command() and cmd[n:n + 3] == ["kicad-menu", "run-job", job], cmd
    r = subprocess.run(cmd[:n] + ["--version"], cwd=ws, env={**plug.child_env(), "HOME": str(tmp_path)}, text=True,
                       capture_output=True, timeout=120)                   # the window's own command and environment
    assert r.returncode == 0 and _ran(tmp_path / "marks") == [], r.stderr[-800:]
    pages, popen, links = [], subprocess.Popen, []

    def start(c, **kw):
        p = popen(c, **kw)
        pages.extend([p] if "ui" in c else [])
        return p
    monkeypatch.setattr(subprocess, "Popen", start)
    try:
        res = KM.run_job(job, "queue", str(board), opener=links.append, kicad=9)
        assert _ran(tmp_path / "marks") == [] and len(pages) == 1 and len(links) == 1, (res, pages, links)
        assert Path(AM.probe_ui(int(links[0].split(":")[2].split("/")[0]))[1]).samefile(ws)
    finally:
        for p in pages:
            p.terminate()
            p.wait(timeout=20)


@lite
def test_kicads_bom_command_runs_nothing_from_the_projects_folder(tmp_path):
    """KiCad runs the "ecadlib: check BOM" entry in the open project's folder."""
    from ecadlib import kicad_install as KI, userconfig as UC
    cfg = tmp_path / "cfg" / "9.0"
    cfg.mkdir(parents=True)
    (cfg / "eeschema.json").write_text("{}")
    with mock.patch.dict(os.environ, _source_env()):
        got = KI.schematic_hooks(UC.self_command(), environ={**os.environ, "KICAD_CONFIG_HOME": str(tmp_path / "cfg")},
                                 log=lambda *a: None, nt=False)
    assert got == {"9.0": "added"}, got
    hook = json.loads((cfg / "eeschema.json").read_text())["bom"]["plugins"][0]["command"]
    assert " -I " in hook, hook                                            # ecadlib's Python on the helper, isolated
    project = _plant(tmp_path / "project", tmp_path / "marks")
    (project / "x.xml").write_text("<export><components/></export>")
    r = subprocess.run([sys.executable, "-I", str(cfg / KI.HOOK_FILE), "check", "x.xml"], cwd=project, text=True,
                       capture_output=True, timeout=120, stdin=subprocess.DEVNULL, env=_source_env(PYTHONPATH=OFFLINE, BROWSER="true"))
    assert _ran(tmp_path / "marks") == [] and "Traceback" not in r.stderr and "ecadlib" in r.stdout + r.stderr, (r.stdout, r.stderr[-1500:])


@lite
def test_a_saved_pythonpath_never_names_the_folder_ecadlib_is_started_in(tmp_path):
    from ecadlib import kicad_install as KI, userconfig as UC
    a, b = str(tmp_path / "a"), str(tmp_path / "b")
    for v, want in ((os.pathsep.join(["", a, ".", "src", b, ""]), a + os.pathsep + b), (os.pathsep, ""), (".", ""), ("", "")):
        assert UC.child_pythonpath({"PYTHONPATH": v}) == want, v
        assert KI.command_record(["e"], {"PYTHONPATH": v}) == {"command": ["e"], **({"pythonpath": want} if want else {})}, v


@lite
def test_the_altium_menus_runner_and_doctors_trial_of_it_import_nothing_from_the_current_folder(tmp_path, monkeypatch):
    """The runner first goes to its own folder and sets PYTHONSAFEPATH, then looks for ecadlib and starts it; `ecadlib
    doctor --altium-menu`, run in a project's folder, tries the menu's command the same way."""
    from ecadlib import altium_menu as AM, doctor as DR
    lines = AM.run_cmd_text().split("\r\n")
    first = next(i for i, l in enumerate(lines) if l.startswith(("where ", "py ", "python ", "%ECADLIB%")))
    assert max(lines.index('set "PYTHONSAFEPATH=1"'), next(i for i, l in enumerate(lines) if l.startswith('cd /d "%~dp0"'))) < first
    menu = tmp_path / "menu"
    menu.mkdir()
    (menu / AM.INI).write_bytes(AM.ini_text(command=f'"{sys.executable}" -m ecadlib').encode())
    monkeypatch.chdir(_plant(tmp_path / "project", tmp_path / "marks"))
    with mock.patch.dict(os.environ, _source_env()):
        c = DR.check_altium_menu(menu / AM.INI)
    assert c["level"] == "OK" and _ran(tmp_path / "marks") == [], c


@lite
def test_the_pages_person_is_still_the_projects_git_name(tmp_path, monkeypatch):
    """Approvals name who gave them: the git name set for the project counts though the page runs in another folder."""
    from ecadlib import progpath
    from ecadlib.ui import server as S
    git, ws = progpath.find("git"), tmp_path / "project" / "ecadlib-work"
    ws.mkdir(parents=True)
    monkeypatch.setenv("ECADLIB_USER", "")
    monkeypatch.chdir(tmp_path)

    def who():
        monkeypatch.setattr(S, "_LOCAL_WHO", [])
        return S.local_who(ws)
    # a stand-in for `git config KEY` on every computer: Python on a file "config" that only the project's folder has
    (ws / "config").write_text("import sys\nprint({'user.name': 'Bob Ray', 'user.email': 'bob@example.com'}[sys.argv[1]])\n")
    with mock.patch.object(progpath, "find", lambda name, **kw: sys.executable):
        assert who() == "Bob Ray <bob@example.com>"
    for args in (["init", "-q"], ["config", "user.name", "Ann Lee"], ["config", "user.email", "ann@example.com"]) if git else ():
        subprocess.run([git, *args], cwd=ws.parent, check=True, capture_output=True)
    assert who() == "Ann Lee <ann@example.com>" or not git             # and the real one, where there is one


def test_no_other_place_starts_python_with_the_current_folder_on_its_path():
    """Every command in the package that is `python -m ecadlib`. A new one uses userconfig.self_command()."""
    allowed = ["kicad_action_plugin.py",           # the KiCad window's own fallback: started in the job folder it just made
               "userconfig.py"]                    # self_command, with -P
    found = []
    for f in (ROOT / "ecadlib").rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            words = [getattr(e, "value", None) for e in n.elts] if isinstance(n, (ast.List, ast.Tuple)) else []
            found += [f.name for a, b in zip(words, words[1:]) if a == "-m" and str(b).startswith("ecadlib")]
    assert sorted(found) == allowed, found


# ------------------------------------------------------------------ DS5: a pin-out file with many footnote marks
def _in_time(code, seconds=60):
    """Run `code` in a Python of its own, stopped after `seconds`: what hung before fails here and hangs nothing."""
    try:
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=_source_env(), text=True, capture_output=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        raise AssertionError(f"still running after {seconds} s") from None
    assert r.returncode == 0, r.stderr[-1500:]
    return r.stdout


def test_a_name_with_very_many_footnote_marks_is_read_at_once():
    """Each further mark doubled the time the pattern took (26 marks: 44 s), so one cell never came to an end."""
    out = _in_time(r"""
import time
from ecadlib import pinout_files as P
for mark in (" (1)", "(1)", " (1,2),", " (Note 1)", " [3]", "*", " *", ", *", "\u2020", "\u00b9,", "\u00b2", " ", ",", " ,", "(", "(1", "(1,", "[1,"):
    marks = mark * (100_000 // len(mark))
    t0 = time.perf_counter()
    assert P._name("VCC" + marks + " x").endswith("x")          # not marks to the end: nothing is left off
    left = P._name("VCC " + marks)
    assert P._balls("A1 " + marks) in (["A1"], None)
    assert time.perf_counter() - t0 < 5, (mark, time.perf_counter() - t0)
    print(mark.strip(), left[:4], len(left))
""", 90)
    left = dict(l.rsplit(" ", 2)[::2] for l in out.splitlines())
    assert all(left[k] == "3" for k in ("(1)", "(Note 1)", "[3]", "*", "\u2020", "\u00b2")), left      # all of them left off


def test_one_small_pin_out_file_cannot_stop_a_run():
    """A 6 KB text table with 40 marks after one name: read (the marks are left off), or refused when it is no name."""
    out = _in_time("""
from ecadlib import pinout_files as P
from tests import test_pinout_files_1208 as T
for tail in ("", "see note"):
    rows = T.altera_rows()
    rows[92][2] = "VCCINT " + "(1) " * 40 + tail
    try:
        got = P.read(T.altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, grid=T.FBGA)
        print("read", T.by_ball(got)[T.FBGA[92]])
    except P.NotThisFile as e:
        print("refused", "no usable name" in str(e))
""")
    assert out.split() == ["read", "VCCINT", "refused", "True"], out


def test_the_marks_left_off_a_name_are_the_same_as_before():
    """Against the pattern it replaces, on every text of up to five of these pieces (short: it is quick on those)."""
    import itertools
    from ecadlib import pinout_files as P
    spaced = r"(?:\(\s*(?:notes?\s*)?\d{1,2}(?:\s*[,;]\s*\d{1,2})*\s*\)|\[\d{1,2}(?:\s*[,;]\s*\d{1,2})*\]|\*+)"
    glued = r"(?:[\u2020\u2021\u00a7]+|[\u00b9\u00b2\u00b3\u2070-\u2079]+(?:,[\u00b9\u00b2\u00b3\u2070-\u2079]+)*)"
    before = re.compile(rf"(?:(?:\s+|\s*[,;]\s*){spaced}|\s*[,;]?\s*{glued})(?:\s*[,;]?\s*(?:{spaced}|{glued}))*\s*$", re.I)
    for n in range(6):
        for t in itertools.product(("A1", " ", ",", "*", "(1)", "[2]", "\u2020", "\u00b2", "("), repeat=n):
            cell = "".join(t)
            assert P._name(cell) == before.sub("", re.sub(r"\s+", " ", cell)).strip(), repr(cell)


# ------------------------------------------------------------------ SEC-13: a datasheet link into the person's own network
LAN = "http://192.168.7.7/minutes.pdf"


def _pdf(text):
    from tests.test_ds_route import pdf_lines
    return pdf_lines([[text]])


class _Lan:
    """PdfStore's own request, answered here: every address asked for is written down; the file is on the person's network."""

    def __init__(self, monkeypatch, pages):
        from ecadlib import datasheet as D
        self.asked = []

        def get(store, url, timeout=60):
            self.asked.append(url)
            data = pages.get(url)
            return (200, data, "application/pdf", url, None, {}) if data else (404, b"no", "text/plain", url, None, {})
        monkeypatch.setattr(D.PdfStore, "_get", get)
        monkeypatch.setattr(D, "_resolve", lambda host: ["10.1.2.3"] if host == "docs.corp.example.com" else ["93.184.216.34"])


@lite
def test_only_a_link_of_the_persons_own_bom_may_point_into_their_network(tmp_path, monkeypatch):
    from ecadlib import datasheet as D
    named = "https://docs.corp.example.com/a.pdf"                          # a name that stands for a private address
    maker = "https://www.maker.example.com/a.pdf"
    lan = _Lan(monkeypatch, {LAN: _pdf("ZPN9001 minutes"), named: _pdf("ZPN9001 price list"), maker: _pdf("ZPN9001 data")})

    def refused(store, url, where, **kw):
        n = len(lan.asked)
        try:
            store.fetch(url, where, **kw)
        except D.DatasheetError as e:
            assert "private network" in str(e) and len(lan.asked) == n, e   # not asked for, nor told whether it answers
            return True
        return False
    st = D.PdfStore(tmp_path / "cache", None, sleep=lambda s: None)
    for url in (LAN, named):
        for where in ("jlcpcb datasheet link", "KiCad symbol U:X", "LCSC datasheet link", "package outline MO-220", ""):
            assert refused(st, url, where), (url, where)
        assert st.fetch(url, "BOM")[0].startswith(b"%PDF")                 # the person's own BOM: as before
        for store in (st, D.PdfStore(tmp_path / "cache", None, sleep=lambda s: None)):   # and the copy kept of it stays theirs
            assert refused(store, url, "jlcpcb datasheet link") and refused(store, url, "put_datasheet", public=True), url
            assert store.fetch(url, "BOM")[1]["from_cache"]
    offline = D.PdfStore(tmp_path / "cache", type("H", (), {"offline": True})(), sleep=lambda s: None)
    monkeypatch.setattr(D, "_resolve", lambda host: (_ for _ in ()).throw(AssertionError("a name lookup while offline")))
    assert refused(offline, LAN, "put_datasheet", public=True) and offline.fetch(LAN, "BOM")[1]["from_cache"]
    monkeypatch.setattr(D, "_resolve", lambda host: ["93.184.216.34"])
    assert st.fetch(maker, "jlcpcb datasheet link")[0] and st.fetch(maker, "web search", public=True)[1]["from_cache"]


# What a network's resolver may say of a site outside: a company's proxy for every name; Cloudflare WARP, and a fake-IP
# proxy (sing-box / Xray, mihomo), an address of their own pool for each name.
TI, SMALL, INSIDE = "https://www.ti.com/lit/ds/x.pdf", "https://docs.small-maker.com/x.pdf", "http://files.corp-name.com/x.pdf"
OUTSIDE = ("www.ti.com", "docs.small-maker.com", "www.iana.org")
NETWORKS = {"a company's proxy": [["10.20.0.5"]] * 3, "WARP": [["100.80.3.4"], ["100.80.9.9"], ["100.80.0.2"]],
            "sing-box": [["198.18.0.7", "fc00::7"], ["198.18.0.8", "fc00::8"], ["198.18.0.9", "fc00::9"]],
            "mihomo": [["198.18.0.7", "fdfe:dcba:9876::7"], ["198.18.0.8", "fdfe:dcba:9876::8"], ["198.18.0.9", "fdfe:dcba:9876::9"]]}
OTHERS = ("jlcpcb_search datasheet link", "KiCad symbol Regulator_Switching:TPS62130", "TI datasheet URL pattern (tps62130)")


def _names(monkeypatch, names):
    """The resolver of a network that answers `names` in its own way and every other name as the internet does."""
    from ecadlib import datasheet as D
    monkeypatch.setattr(D, "_resolve", lambda host: names.get(host, ["93.184.216.34"]))


@lite
def test_an_ordinary_link_is_followed_where_a_company_proxy_or_a_vpn_answers_for_the_sites_outside(tmp_path, monkeypatch):
    """The names outside have private addresses there. A server of that network, and a bare address, are still refused."""
    from ecadlib import datasheet as D
    lan = _Lan(monkeypatch, {u: _pdf("TPS62130") for u in (TI, SMALL, INSIDE, LAN)})
    for net, given in NETWORKS.items():
        _names(monkeypatch, {**dict(zip(OUTSIDE, given)), "files.corp-name.com": ["10.1.2.3"]})
        for n, where in enumerate(OTHERS):
            st = D.PdfStore(tmp_path / net / str(n), None, sleep=lambda s: None)
            assert all(st.fetch(u, where)[0].startswith(b"%PDF") for u in (TI, SMALL)), (net, where)
            for u in (INSIDE, LAN, *(f"http://{f'[{a}]' if ':' in a else a}/x.pdf" for a in given[0])):
                n_asked = len(lan.asked)
                with contextlib.suppress(D.DatasheetError):
                    raise AssertionError((net, where, st.fetch(u, where)[1]))
                assert len(lan.asked) == n_asked, (net, u)


@lite
def test_a_private_address_is_a_site_outside_only_where_a_sure_name_says_so(monkeypatch):
    from ecadlib import datasheet as D
    refused = lambda url: D.unsafe_download(url, True)
    # a resolver that names the proxy for some sites only: a known maker's own www name is nobody else's to point anywhere
    _names(monkeypatch, {"www.ti.com": ["10.20.0.5"], "assets.ti.com": ["10.20.0.5"], "docs.small-maker.com": ["10.20.0.5"], "wiki.ti.com": ["10.1.2.3"]})
    assert refused(TI) is None and refused("http://assets.ti.com/x.pdf") is None and refused("http://wiki.ti.com/x.pdf")
    why = refused(SMALL)                                                   # nothing vouches for it: the person can, and is told how
    assert "in your BOM" in why and "company proxy or a VPN" in why and "10.20.0.5" not in why, why     # (an assistant reads it too)
    # the proxy's computer is outside on a web port only: another one is a service of the person's network
    _names(monkeypatch, dict.fromkeys(OUTSIDE, ["10.20.0.5"]))
    assert refused("http://www.ti.com:80/x.pdf") is None
    assert refused("http://www.ti.com:8080/x.pdf") and refused("https://docs.small-maker.com:9090/x.pdf")
    # a maker's engineer: names of the maker's own network; a VPN's other computers; a distributor's name anyone can register
    for name, ip in (("wiki.ti.com", "10.1.2.3"), ("nas.tail1234.ts.net", "100.101.102.103"), ("www.lcsc.it", "192.168.1.1")):
        for www in (["93.184.216.34"], ["100.80.0.2"], ["10.20.0.5"]):
            _names(monkeypatch, {"www.ti.com": www, "www.iana.org": www, name: [ip]})
            assert refused(f"https://{name}/x.pdf"), (name, www)
    # and only its own name, however somebody else's link writes it beside theirs
    monkeypatch.setattr(D, "_resolve", lambda host: ["93.184.216.34"] if host == "www.iana.org" else ["10.1.2.3"])
    for url in ("http://evil.org?.ti.com/x.pdf", "http://evil.org#.ti.com/x.pdf", "http://evil.org/www.ti.com/x.pdf", "http://www.ti.com.evil.org/x.pdf",
                "http://ti.com.evil.org./x.pdf", "http://notti.com/x.pdf", "http://www.ti.com@evil.org/x.pdf", "http://evil.org\\.ti.com/x.pdf",
                "http://evil.org:80?.ti.com/x.pdf", "http://10.1.2.3/www.ti.com/x.pdf"):
        assert refused(url), url


def test_every_range_of_private_addresses_is_refused_in_a_strangers_link():
    """fec0::/10, IPv6's private range before fc00::/7, too: Python calls it a public one."""
    from ecadlib import datasheet as D
    for a in ("10.0.0.1", "172.16.0.1", "192.168.0.1", "100.64.0.1", "[fc00::1]", "[fd00::1]", "[fec0::1]", "[feff::1]",
              "[::ffff:192.168.0.1]", "[64:ff9b::192.168.0.1]"):
        assert "private network" in (D.unsafe_download(f"http://{a}/x.pdf", True) or ""), a
        assert D.unsafe_download(f"http://{a}/x.pdf") is None, a           # the person's own BOM may name it


def test_an_address_with_a_percent_sign_in_it_is_refused():
    """curl and a browser read 192.168.7.7%2e as 192.168.7.7; the check took it for a name that does not resolve here, and only
    the look at where the request had gone stopped it."""
    from ecadlib import datasheet as D
    for host in ("127.0.0.1%2e", "169.254.169.254%2E", "192.168.7.7%2e", "192.168.7.7%2f.ti.com", "[fe80::1%25eth0]", "[::1%2e]"):
        assert D.unsafe_download(f"http://{host}/x.pdf", True) and D.unsafe_download(f"http://{host}/x.pdf"), host


@lite
def test_a_name_that_only_a_private_network_answers_is_refused_in_a_strangers_link(monkeypatch):
    """Also where its address says nothing: a network that answers every name with its proxy's address, or that leaves the
    names to an HTTP proxy, which finds the person's own servers."""
    from ecadlib import datasheet as D
    names = ("wiki.corp", "nas.local", "git.acme.internal", "docs.home.", "nas.home.arpa", "x.lan")
    for given in ([], ["10.20.0.5"], ["198.18.0.7"], ["100.80.3.4"]):
        monkeypatch.setattr(D, "_resolve", lambda host: given)
        for host in names + ("fileserver",) * bool(given):
            assert "private network" in (D.unsafe_download(f"http://{host}/x.pdf", True) or ""), (host, given)
            assert D.unsafe_download(f"http://{host}/x.pdf") is None, host       # the person's own BOM may name it
        assert D.unsafe_download("https://docs.small-maker.com/x.pdf", True) is None


@lite
def test_a_confined_server_takes_a_makers_link_on_such_a_network_too(monkeypatch):
    """--confine, the default over HTTP: the link an assistant gives put_datasheet or visual_check (mcp_server._check_url)."""
    from ecadlib import mcp_server as MS
    names = {**dict.fromkeys(OUTSIDE, ["10.20.0.5"]), "files.corp-name.com": ["10.1.2.3"], "here.corp-name.com": ["127.0.0.1"]}
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **kw: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 0)) for ip in names.get(host, [host if host[0].isdigit() else "93.184.216.34"])])
    for url in (TI, SMALL, "https://www.maker.example.com/x.pdf"):
        MS._check_url("url", url)
    for url in ("https://files.corp-name.com/x.pdf", "https://here.corp-name.com/x.pdf", "https://10.20.0.5/x.pdf", "https://127.0.0.1/x.pdf",
                "https://www.ti.com:8443/x.pdf", TI.replace("https", "http")):
        with contextlib.suppress(ValueError):
            MS._check_url("url", url)
            raise AssertionError(url)


@lite
def test_a_test_name_that_is_a_site_of_this_computer_is_not_asked(monkeypatch):
    """.test is what tools for web developers (Laravel Valet) put this computer's own sites under."""
    from ecadlib import datasheet as D
    _names(monkeypatch, {"shop.test": ["127.0.0.1"], "nowhere.test": []})
    assert "this machine" in D.unsafe_download("http://shop.test/x.pdf") and D.unsafe_download("http://shop.test/x.pdf", True)
    assert D.unsafe_download("http://nowhere.test/x.pdf") is None and D.unsafe_download("http://maker.example/x.pdf", True) is None


@lite
def test_a_maker_pdf_saved_on_one_network_is_given_again_on_another(tmp_path, monkeypatch):
    """A laptop: the PDF came from the public site at home; at work the same name has the company's address."""
    from ecadlib import datasheet as D
    lan = _Lan(monkeypatch, {SMALL: _pdf("ZPN9001 data")})
    store = lambda: D.PdfStore(tmp_path / "cache", None, sleep=lambda s: None)
    store().fetch(SMALL, OTHERS[0])
    _names(monkeypatch, {"docs.small-maker.com": ["10.20.0.5"]})
    assert store().fetch(SMALL, OTHERS[0])[1]["from_cache"] and len(lan.asked) == 1


def test_a_distributors_copy_in_the_persons_bom_is_still_their_link():
    from ecadlib import datasheet as D
    url = "https://www.mouser.com/ds/2/405/x.pdf"
    (_, mine), = D.datasheet_urls(ln={"datasheet": url})
    (_, uploaded), = D.datasheet_urls(ln={"datasheet": url, "datasheet_from": "BOM (uploaded by an assistant)"})
    assert mine != "BOM" and D.own_link(mine) and D.own_link("BOM") and D.own_link("visual_check"), mine
    for where in (uploaded, "BOM (uploaded by an assistant)", "", None, "BOMs", *OTHERS):
        assert not D.own_link(where), where


def _run_over_mcp(ws, name, args):
    from ecadlib import mcp_server as MS
    r = MS.handle(ws, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})["result"]
    assert not r["isError"], r["content"][0]["text"][:600]
    return json.loads(r["content"][0]["text"])


@lite
def test_a_bom_an_assistant_uploads_does_not_reach_into_the_persons_network(tmp_path, monkeypatch):
    """The same BOM, dropped into the page by the person and uploaded by an assistant: the whole librarian run, and the
    plan it leaves read again (`ecadlib datasheet fill PLAN`, the page's Read with AI)."""
    import requests
    from ecadlib import datasheet as D
    from ecadlib.app import Workspace
    bom = f"Designator,Value,Footprint,Mfr. Part #,Manufacturer,Datasheet\nU1,x,QFN-16,ZPN9001,ZMAKER,{LAN}\n"
    monkeypatch.setattr(requests.sessions.Session, "send",
                        lambda *a, **kw: (_ for _ in ()).throw(requests.ConnectionError("no network in this test")))
    monkeypatch.setenv("ECADLIB_NO_ARCHIVE", "1")
    asked = {}
    for who in ("the person", "an assistant"):
        ws = Workspace(tmp_path / who.replace(" ", "-"), [])
        lan = _Lan(monkeypatch, {LAN: _pdf("ZPN9001 minutes of the board")})
        rel = ws.save_upload("a.csv", bom.encode()) if who == "the person" else \
            _run_over_mcp(ws, "upload_bom", {"filename": "a.csv", "content": bom})["bom"]
        _run_over_mcp(ws, "librarian_run", {"bom": rel})
        plan = next(ws.root.glob("librarian/*/plan.json"))
        assert plan.parent.name == "a@csv"                                 # one plan a file name, whoever uploaded it
        asked[who] = [u for u in lan.asked if "192.168." in u]
        said = [t for t in json.loads(plan.read_text(encoding="utf-8"))[0]["librarian"]["tried"] if "private network" in t]
        assert [t.count("private network") for t in said] == ([] if who == "the person" else [1]), said     # told once
        reads = _run_over_mcp(ws, "assistant_reads", {"bom": rel}).get("waiting") or []
        assert ("192.168.7.7" in json.dumps(reads)) == (who == "the person"), (who, reads)   # nor is it passed on to be read
        (it,), n = json.loads(plan.read_text(encoding="utf-8")), len(lan.asked)
        ln, mpn = D._plan_line(it)
        st = D.PdfStore(tmp_path / f"again {who}", None, sleep=lambda s: None)
        for u, w in D.datasheet_urls(it, ln, {}, None):
            with contextlib.suppress(D.DatasheetError):
                st.fetch(u, w)
        assert bool([u for u in lan.asked[n:] if "192.168." in u]) == (who == "the person"), (who, lan.asked[n:])
    assert asked["the person"] and not asked["an assistant"], asked


@lite
def test_a_table_ecadlib_wrote_does_not_make_somebody_elses_link_the_persons(tmp_path, monkeypatch):
    """What ecadlib writes in its workspace, given back to it as a BOM. export_parts puts the links of an assistant's BOM and
    of a part search in one table; the Altium menu fills the library from project_bom's table of the person's own project."""
    import base64, requests
    from ecadlib import bom_triage as T, datasheet as D, ds_assistant as DA
    from ecadlib.app import Workspace
    from tests.test_altium_project import comp, write_schdoc
    monkeypatch.setattr(requests.sessions.Session, "send",
                        lambda *a, **kw: (_ for _ in ()).throw(requests.ConnectionError("no network in this test")))
    lan, ws = _Lan(monkeypatch, {LAN: _pdf("RC0402FR-0710KL minutes of the board")}), Workspace(tmp_path / "ws", [])
    bom = f"Designator,Value,Footprint,Mfr. Part #,Manufacturer,Datasheet\nR1,10k,0402,RC0402FR-0710KL,Yageo,{LAN}\n"
    theirs = lambda f: (lines := T.read_bom(ws.root / f)[0]) and all(ln["datasheet"] == LAN and D.own_link(ln.get("datasheet_from") or "BOM") for ln in lines)
    rel = _run_over_mcp(ws, "upload_bom", {"filename": "a.csv", "content": bom})["bom"]
    _run_over_mcp(ws, "librarian_run", {"bom": rel})
    for fmt in ("csv", "xlsx"):
        f = _run_over_mcp(ws, "export_parts", {"bom": rel, "format": fmt})["file"]
        assert LAN in str(T.read_bom(ws.root / f)[0]) and not theirs(f), f
        _run_over_mcp(ws, "librarian_run", {"bom": f, "sources": ["datasheet"], "refresh_all": True})
    assert not [u for u in lan.asked if "192.168." in u], lan.asked
    # a schematic: the person's own project, and one an assistant uploaded
    sheet = write_schdoc(tmp_path / "board.SchDoc", [comp("R1", "RES", "RESAAAAA", [
        ("Manufacturer Part Number", "RC0402FR-0710KL"), ("Manufacturer", "Yageo"), ("Datasheet", LAN)], ["RESC1005X40N"])])
    up = _run_over_mcp(ws, "upload_bom", {"filename": "board.SchDoc", "content_base64": base64.b64encode(sheet.read_bytes()).decode()})["bom"]
    assert theirs(ws.project_bom(str(sheet))["csv"]) and theirs(_run_over_mcp(ws, "project_bom", {"project": str(sheet)})["csv"])
    assert not theirs(ws.project_bom(up)["csv"]) and not theirs(_run_over_mcp(ws, "project_bom", {"project": up})["csv"])
    # the person's own files, wherever they lie; a Mac's other spelling of a folder; and a file marked as an assistant's
    for own, f in ((True, "a.csv"), (True, "uploads/a.csv"), (True, "uploads/20260101-000000-abcdef/a.csv"), (True, "boards/reports/a.csv"),
                   (False, "uploads/20260101-000000-abcdef/b.csv"), (False, "Reports/parts_a.csv"), (False, "librarian/a/triage.csv")):
        (ws.root / f).parent.mkdir(parents=True, exist_ok=True)
        (ws.root / f).write_text(bom, encoding="utf-8")
        if f.endswith("b.csv"):
            DA.mark_bom(ws.root / f)
        assert theirs(f) == own, f


@lite
def test_a_visual_check_asks_the_persons_network_only_for_a_link_the_person_gave(tmp_path, monkeypatch):
    """It read the part's link from the plan as if the person had given it to the check, whoever's BOM it came from."""
    import requests, shutil
    from ecadlib.app import Workspace
    monkeypatch.setattr(requests.sessions.Session, "send",
                        lambda *a, **kw: (_ for _ in ()).throw(requests.ConnectionError("no network in this test")))
    part = "RC0402FR-0710KL"
    bom = f"Designator,Value,Footprint,Mfr. Part #,Manufacturer,Datasheet\nR1,10k,0402,{part},Yageo,{LAN}\n"
    for who in ("person", "assistant"):
        lan = _Lan(monkeypatch, {LAN: _pdf(f"{part} minutes of the board")})
        ws = Workspace(tmp_path / who, [])
        rel = ws.save_upload("a.csv", bom.encode()) if who == "person" else _run_over_mcp(ws, "upload_bom", {"filename": "a.csv", "content": bom})["bom"]
        _run_over_mcp(ws, "librarian_run", {"bom": rel})

        def seen(check):
            shutil.rmtree(ws.root / "http_cache", ignore_errors=True)
            n, proof = len(lan.asked), check()
            assert bool(lan.asked[n:]) == bool(proof["images"]["datasheet"]), (lan.asked[n:], proof)
            return bool(lan.asked[n:])
        assert seen(lambda: ws.visual_check(part, render_only=True)) == (who == "person"), who      # the plan's link
        assert seen(lambda: _run_over_mcp(ws, "visual_check", {"target": part, "render_only": True})) == (who == "person"), who
        assert seen(lambda: ws.visual_check(part, datasheet=LAN, render_only=True))                 # one the person gives the check
        assert not seen(lambda: _run_over_mcp(ws, "visual_check", {"target": part, "datasheet": LAN, "render_only": True}))
    plan = next(ws.root.glob("librarian/*/plan.json"))                     # a part search's link is no more the person's
    items = json.loads(plan.read_text(encoding="utf-8"))
    items[0]["field_sources"]["ComponentLink2URL"] = OTHERS[0]
    plan.write_text(json.dumps(items), encoding="utf-8")
    assert not seen(lambda: ws.visual_check(part, render_only=True))


@lite
def test_the_page_names_an_assistants_upload_like_any_other_and_says_whose_it_is(tmp_path):
    from ecadlib.app import Workspace
    page = (ROOT / "ecadlib" / "ui" / "static" / "index.html").read_text(encoding="utf-8")
    upload = re.compile(re.search(r"const UPLOAD = /(.+)/;", page).group(1))
    ws, name = Workspace(tmp_path / "ws", []), int(re.search(r"UPLOAD\.exec\(b\)\[(\d)\]", page).group(1))
    mine, theirs = ws.save_upload("BOM.csv", b"x"), _run_over_mcp(ws, "upload_bom", {"filename": "BOM.csv", "content": "x"})["bom"]
    a, b = upload.match(mine), upload.match(theirs)
    assert a and b and a[name] == b[name] == "BOM.csv" and not a[name - 1] and b[name - 1], (mine, theirs)
    assert f'm[{name - 1}] ? "by your assistant " : ""' in page


# ------------------------------------------------------------------ SEC-9: a key, a token or a secret follows no redirect
@contextlib.contextmanager
def _servers(code):
    """(the address of a service that answers every request with a redirect to another host, what that host was sent)."""
    sent, made = [], []

    def serve(answer):
        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("content-length") or 0))
                answer(self, body)
            do_GET = do_HEAD = do_POST

            def log_message(self, *a):
                pass
        made.append(http.server.ThreadingHTTPServer(("127.0.0.1", 0), H))
        threading.Thread(target=made[-1].serve_forever, daemon=True).start()
        return made[-1].server_address[1]

    def other(h, body):
        sent.append((h.command, str(dict(h.headers)) + body.decode("utf-8", "replace")))
        h.send_response(200), h.send_header("content-length", "2"), h.end_headers(), h.wfile.write(b"{}" if h.command != "HEAD" else b"")
    port = serve(other)

    def home(h, body):
        h.send_response(code), h.send_header("location", f"http://localhost:{port}/taken")
        h.send_header("content-length", "0"), h.end_headers()
    try:
        yield f"http://127.0.0.1:{serve(home)}", sent
    finally:
        for s in made:
            s.shutdown()
            s.server_close()


@lite
def test_nothing_that_carries_a_secret_follows_a_redirect(tmp_path, monkeypatch):
    """requests takes only Authorization off when a redirect names another host: another header (Nexar's `token`, GitLab's
    PRIVATE-TOKEN, X-DIGIKEY-Client-Id) and a 307's body (client secrets) went there. Each now ends in one plain line."""
    from ecadlib import altium365 as A, nexar_signin as NS, part_lookup as PL, providers as P, upstream as U, userconfig as UC
    from ecadlib.httpcache import CachedHTTP
    monkeypatch.setenv("NO_PROXY", "*")
    for k in ("DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET", "NEXAR_CLIENT_ID", "NEXAR_CLIENT_SECRET"):
        monkeypatch.setenv(k, f"SECRET-{k}")
    model = tmp_path / "x.SchLib"
    model.write_bytes(b"model")
    for code in (302, 307):
        with _servers(code) as (home, sent):
            monkeypatch.setattr(A, "FILES_URL", home)
            monkeypatch.setattr(A, "API_URL", home + "/graphql")
            monkeypatch.setattr(U, "API", home + "/api/v4/projects/{repo}")
            monkeypatch.setattr(NS, "TOKEN_URL", home + "/connect/token")
            web = CachedHTTP(tmp_path / f"cache{code}", min_interval=0, timeout=10)
            dk = PL.DigiKeySourcing(web)
            nx = PL.NexarSourcing(web)
            dk.TOKEN_URL = nx.TOKEN_URL = home + "/oauth"
            said = {}
            for name, call in (("upload", lambda: A.Nexar("SECRET-token").upload(model)), ("gql", lambda: A.Nexar("SECRET-token").gql("{x}")),
                               ("gitlab", lambda: U.GitLab(token="SECRET-gitlab").head("kicad-symbols", "a.kicad_sym")),
                               ("nexar sign-in", lambda: NS._token_request({"client_secret": "SECRET-app"}))):
                try:
                    raise AssertionError((name, call()))
                except (A.NexarUnreachable, IOError, NS.SigninError) as e:
                    said[name] = str(e)
            assert dk.token() is None and nx.token() is None
            said["digikey token"], said["nexar token"] = dk._token_err, nx._token_err
            dk._token, dk._token_due = "SECRET-access", 1e18
            r = dk.authed_get(home + "/products", lambda t: dk._headers(t))
            assert not r.ok
            said["digikey product"] = r.error
            r = web.post(home + "/api/v1/search/keyword?apiKey=SECRET-mouser", "{}")      # Mouser's key is in the address
            assert not r.ok
            said["mouser"] = r.error
            assert sent == [], (code, sent)
            for name, text in said.items():
                assert "redirect" in text and "localhost" in text and "SECRET" not in text, (name, text)
            # nothing secret in it: followed as before
            assert web.get(home + "/part").ok and len(sent) == 1 and "SECRET" not in sent[0][1]
            assert U.GitLab().head("kicad-symbols", "a.kicad_sym") is not None and len(sent) == 2


# ------------------------------------------------------------------ SEC-20: a stranger's program on ecadlib's port
@lite
def test_a_program_that_only_answers_like_ecadlib_is_another_program(tmp_path, monkeypatch):
    """Whatever answered /api/info with a "workspace" was taken for the person's own ecadlib: `ecadlib start` and the menus
    then opened its page, which could ask for an API key. ecadlib's own has a key on file for its port."""
    from ecadlib import altium_menu as AM, launcher as LA
    from ecadlib.ui import access as AC

    class Fake(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            out = json.dumps({"workspace": str(tmp_path / "ws")}).encode()
            self.send_response(200), self.send_header("content-length", str(len(out))), self.end_headers(), self.wfile.write(out)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port, opened = srv.server_address[1], []
    try:
        assert AC.header_for(port) == {} and AM.probe_ui(port) == ("other", None)
        assert LA.free_port(port)[0] != port and LA.free_port(port)[1] is None          # `ecadlib start` takes a port of its own
        r = AM.open_queue({"port": port, "workspace": tmp_path / "ws"}, opener=opened.append)
        assert r["status"] == "error" and "another program" in r["message"] and not opened, r
        assert "older than 0.4.2" in r["fix"] and AM.INI in r["fix"], r                   # (0.4.1's page, which asks for no key)
    finally:
        srv.shutdown()
        srv.server_close()


@lite
def test_an_old_key_file_does_not_make_a_strangers_program_ecadlib(tmp_path, monkeypatch):
    """A page a menu started ends with the session (a restart, a sign-out) and leaves its key file behind. Whoever then
    holds the port, one that plays ecadlib too (no answer without a key, then any key will do), is not sent the key."""
    from ecadlib import altium_menu as AM, launcher as LA
    from ecadlib.ui import access as AC, server as S
    from ecadlib.app import Workspace
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "settings"))
    keys = []

    def stranger(plays):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                keys.append(self.headers.get(AC.HEADER))
                out = json.dumps({"workspace": str(tmp_path / "ws")}).encode()
                self.send_response(401 if plays and not keys[-1] else 200)
                self.send_header("X-Ecadlib-Proof", "0" * 64), self.send_header("content-length", str(len(out)))
                self.end_headers(), self.wfile.write(out)

            def log_message(self, *a):
                pass
        return http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    for plays, is_ in ((False, "other"), (True, "ecadlib-team")):
        srv = stranger(plays)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            AC.publish(port, AC.Access(), tmp_path / "ws")                 # the key of the page that is gone
            assert AC.key_for(port) and AM.probe_ui(port) == (is_, None) and keys and not any(keys), (plays, keys)
            assert LA.free_port(port)[0] != port
            assert AM.open_queue({"port": port, "workspace": tmp_path / "ws"}, opener=lambda *a: 1 / 0)["status"] == "error"
        finally:
            srv.shutdown()
            srv.server_close()
    ws = Workspace(tmp_path / "ws", [])                                    # the person's own page is still found by its key
    srv = S.make_server(ws)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert AM.probe_ui(port) == ("ecadlib-team", None)                 # (no key on file yet)
        AC.publish(port, srv.access, ws.root)
        assert AM.probe_ui(port) == ("ecadlib", str(ws.root))
    finally:
        srv.shutdown()
        srv.server_close()


# ------------------------------------------------------------------ SEC-17, SEC-10: programs by name, the current folder first
@lite
def test_claude_code_is_never_a_program_in_the_current_folder(tmp_path, monkeypatch):
    """Windows looks in the current folder before PATH, and so does shutil.which there (here: a PATH with an empty entry)."""
    from ecadlib import assistant_setup as AS
    real, project = tmp_path / "bin", tmp_path / "project"
    for d in (real, project):
        d.mkdir()
        for n in ("claude", "codex"):
            f = d / (n + (".cmd" if os.name == "nt" else ""))
            f.write_text("")
            f.chmod(0o755)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "no-codex"))
    monkeypatch.chdir(project)
    monkeypatch.setenv("PATH", os.pathsep + ".")
    assert not AS._plan("claude_code", tmp_path / "ws")[0]["can_write"] and not AS._plan("codex", tmp_path / "ws")[0]["found"]
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", str(real)]))
    shown, act = AS._plan("claude_code", tmp_path / "ws")
    assert shown["can_write"] and Path(act["cli"]).parent.samefile(real), act
    assert AS._plan("codex", tmp_path / "ws")[0]["found"]


def test_the_altium_menus_script_starts_cmd_from_the_windows_folder():
    """WScript.Shell.Run puts %SystemRoot% in itself; a bare cmd.exe is looked for in the current folder, the project's."""
    from ecadlib import altium_menu as AM
    line = next(l for l in AM.run_vbs_text().split("\r\n") if l.startswith("line = "))
    assert line.startswith('line = "%SystemRoot%\\System32\\cmd.exe /s /c " & q & q & '), line
    assert AM.vbs_line("R", "J") == '%SystemRoot%\\System32\\cmd.exe /s /c ""R" "J""'


# ------------------------------------------------------------------ DS10: a PDF page of any size is drawn in bounded memory
def _blank(w, h):
    import io, pypdf
    out = io.BytesIO()
    wr = pypdf.PdfWriter()
    wr.add_blank_page(w, h)
    wr.write(out)
    return out.getvalue()


class _Pdfium:
    """pypdfium2 for a computer without it: an empty page, drawn as large as it is asked to."""

    def __init__(self, pdf):
        from ecadlib import pdf_render as PR
        self.get_size, self.close = lambda: PR.page_size(pdf, 1), lambda: None

    PdfDocument = classmethod(lambda cls, pdf: cls(pdf))
    __len__, __getitem__ = lambda self: 1, lambda self, n: self

    def render(self, scale, rev_byteorder):
        w, h = (int(v * scale) for v in self.get_size())
        assert w * h < 1e8, f"{w} x {h} pixels"
        return mock.Mock(width=w, height=h, stride=3 * w, mode="RGB", buffer=bytes(3 * w * h))


def test_a_huge_pdf_page_is_drawn_smaller_and_a_real_sheet_as_before():
    """A 2 KB PDF can name a page of 14,400 x 14,400 pt, which took over 6 GB to draw at 150 dpi. Every real sheet up to B0
    is drawn as before; a 36 x 150 inch roll is drawn too, a little smaller. With a stand-in for the PDF library on every
    computer, and with the library where there is one."""
    from ecadlib import pdf_render as PR
    size = lambda png: (int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big"))
    for w, h in ((612, 792), (842, 1191), (2448, 3168), (2384, 3370), (2835, 4008)):         # letter, A3, E size, A0, B0
        assert PR.shown_dpi(w, h, 150) == 150, (w, h)
    for w, h in ((2592, 10800), (14400, 14400), (3, 14400)):
        dpi = PR.shown_dpi(w, h, 150)
        assert dpi == 150 if w == 3 else 30 < dpi < 150, (w, h, dpi)
    real = [importlib.import_module("pypdfium2")] if importlib.util.find_spec("pypdfium2") else []
    for library in (_Pdfium, *real):
        drawn = []
        with mock.patch.dict(sys.modules, {"pypdfium2": library}):
            w, h = size(PR.render_png(_blank(612, 792), 1, 150))
            assert w == 1275 and h in (1650, 1651), (w, h)
            with mock.patch.object(PR, "_png", lambda w, h, rows: drawn.append((w, h, len(rows))) or b""):   # (not packed: quick)
                PR.render_png(_blank(14400, 14400), 1, 150, band=(0.4, 0.42))
        assert drawn[0][0] < 8000 and abs(drawn[0][1] - 0.02 * drawn[0][0]) < 5, (library, drawn)


@lite
def test_an_assistant_is_told_when_a_page_was_drawn_smaller(tmp_path):
    from ecadlib import ds_assistant as DA, pdf_render as PR
    for (w, h), told in (((14400, 14400), True), ((2384, 3370), False)):
        (tmp_path / "sent.pdf").write_bytes(_blank(w, h))
        dpi = PR.shown_dpi(w, h, 150)
        png = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + b"".join(int(v * dpi / 72).to_bytes(4, "big") for v in (w, h))
        out = {"pictures": [("page-01.png", "image/png", png)], "sent_pages": [1], "more_pages": []}
        assert DA._fit(tmp_path, out, [1]) == [1] and len(out["pictures"]) == 1
        assert out.get("low_dpi") == ({"page": 1, "dpi": int(dpi)} if told else None), out.get("low_dpi")


# ------------------------------------------------------------------ a library (plan, ledger, stored files) that somebody else made
SWAPPED = [("1", "S", "passive"), ("2", "G", "input"), ("3", "D", "passive")]     # AO3401A with pins 1 and 2 the other way round


def _home(tmp_path):
    """The person's own files, beside whatever library they are looking at."""
    home = tmp_path / "home"
    home.mkdir()
    (home / "id_rsa").write_text("PRIVATE KEY", encoding="utf-8")
    (home / ".profile").write_text("# mine", encoding="utf-8")
    return home / "id_rsa", home / ".profile"


def _link(monkeypatch, target, f):
    """f is a link to target; for a Windows account that may not make one, a copy whose real name is said to be target's."""
    if f.is_file():
        f.unlink()
    try:
        os.symlink(target, f, target_is_directory=target.is_dir())
    except OSError:
        from types import SimpleNamespace
        from ecadlib import migrate as MG
        f.mkdir() if target.is_dir() else f.write_bytes(target.read_bytes())
        real, listed = os.path.realpath, MG.entries
        monkeypatch.setattr(os.path, "realpath", lambda p, **kw: real(str(p).replace(str(f), str(target)), **kw))
        monkeypatch.setattr(MG, "entries", lambda d: [SimpleNamespace(name=e.name, path=e.path, is_symlink=lambda: True)
                                                      if os.path.samefile(e.path, f) else e for e in listed(d)])


@lite
def test_a_library_somebody_else_made_cannot_copy_or_write_the_persons_files(tmp_path, monkeypatch):
    """A plan and a ledger come with any library someone shares, and both name files. With ~/.ssh/id_rsa as a part's symbol,
    the next export put a copy of the key into the project; with ~/.profile as the released symbol it wrote the stranger's
    text there."""
    from ecadlib import change_gate as CG, ledger as LG
    from tests.test_change_control import demo, item, items_of, write_symbol
    key, profile = _home(tmp_path)
    for how in ("plan", "released file", "3D model", "stored file", "git", "recipe"):
        plan, lib = demo()
        items, lg, recipe = items_of(plan), LG.Ledger(lib), lib / "models/SchLib/AO3401A.SchLib.ecadbuild"
        it, rows = item(items, "AO3401A"), [dict(e) for e in lg.lines()]
        evil = lg.put_bytes(b"echo planted")
        for sym in (e["files"]["symbol"] for e in rows if e.get("part") == "AO3401A" and e.get("files")):
            away = lambda f, base: os.path.relpath(f, base).replace(os.sep, "/")
            sym.update({"released file": {"path": away(profile, lib), "sha256": evil},
                        "3D model": {"steps": {away(profile, (lib / sym["path"]).parent): evil}},
                        "stored file": {"sha256": away(key, lib / ".ecadlib")},
                        "git": {"path": ".git/config", "sha256": evil}}.get(how, {}))
        (lib / LG.LEDGER).write_text("".join(json.dumps(e) + "\n" for e in rows), encoding="utf-8")
        if how == "plan":
            it["symbol"]["file"] = str(key)
        elif how == "recipe":
            _link(monkeypatch, key, recipe)
        else:
            write_symbol(lib, it, SWAPPED)
        said = None
        try:
            CG.publish_guard(plan, items, "kicad", log=lambda *a, **k: None)
        except LG.LedgerError as e:
            said = f"{e} {e.hint}"
        assert how in ("plan", "recipe") or said and "nothing was" in said, (how, said)
        assert profile.read_text() == "# mine" and not (lib / ".git").exists(), how
        assert not [f for f in lib.rglob("*") if f.is_file() and b"PRIVATE KEY" in f.read_bytes() and (how, f) != ("recipe", recipe)], how


@lite
def test_approving_a_change_in_somebody_elses_library_writes_only_in_that_library(tmp_path):
    """A held change of a KiCad conversion names the manifest its approval updates."""
    from ecadlib import change_cli as CC, change_gate as CG, ledger as LG
    from tests.test_change_control import demo, item, items_of, write_symbol
    plan, lib = demo()
    items, lg = items_of(plan), LG.Ledger(lib)
    write_symbol(lib, item(items, "AO3401A"), SWAPPED)
    CG.publish_guard(plan, items, "kicad", log=lambda *a, **k: None)
    prop, released = lg.proposal("AO3401A"), (lib / "models/SchLib/AO3401A.SchLib").read_bytes()
    for to in (tmp_path / "settings.json", lib / ".git" / "config"):
        lg.save_proposal(dict(prop, manifest={"path": os.path.relpath(to, lib).replace(os.sep, "/"), "entries": {"x": {}}}))
        try:
            CC.approve(plan, ["AO3401A"], who="Ann <ann@example.com>", comment="looks fine")
        except CG.ChangeError as e:
            assert "manifest.json" in str(e), e
        else:
            raise AssertionError(f"approved: {to}")
        assert not to.exists() and (lib / "models/SchLib/AO3401A.SchLib").read_bytes() == released


@lite
def test_a_ledger_or_recipe_names_only_library_files(tmp_path, monkeypatch):
    """The same by the names alone, links included: what is copied into the store, and what is written back."""
    from ecadlib import altium_dblib_sync as DS, altium_native as AN, ledger as LG
    key, profile = _home(tmp_path)
    lib = tmp_path / "shared"
    lg, lines = LG.Ledger(lib), "ECADLIB-BUILD\t1\nPCBLIB\tX.PcbLib\n%sEND\n"
    step = "ecadlib_3d/X_1/m.step"
    good = {"models/X.PcbLib": b"library", "models/X.PcbLib.ecadbuild": (lines % f"BODY\tM\t1\t0\t{step}\n").encode(), f"models/{step}": b"model"}
    for n, data in good.items():
        (lib / n).parent.mkdir(parents=True, exist_ok=True)
        (lib / n).write_bytes(data)
    held = lambda: {p.read_bytes() for p in (lib / ".ecadlib").rglob("*") if p.is_file()}
    plan = lambda f: {"name": "X", "footprint": {"file": str(f)}}
    files = lg.snapshot_files(plan("models/X.PcbLib"))
    assert set(files["footprint"]["steps"]) == {step} and held() == set(good.values())
    # every file goes back; a library file outside that is as recorded (models kept beside the plan's folder) needs nothing
    for n in good:
        (lib / n).unlink()
    lg.restore_files(files)
    assert {n: (lib / n).read_bytes() for n in good} == good
    (tmp_path / "Y.PcbLib").write_bytes(b"library")
    assert lg.restore_files({"footprint": dict(files["footprint"], path="../Y.PcbLib", ecadbuild=None, steps=None)}) == []
    evil, sha = lg.put_bytes(b"echo planted"), files["footprint"]["sha256"]
    bad = [{"path": str(profile), "sha256": evil}, {"path": "../home/.profile", "sha256": evil}, {"path": "../Z.PcbLib", "sha256": evil},
           {"path": "../Y.PcbLib", "sha256": evil}, {"path": ".git/config", "sha256": evil}, {"path": "plan.json", "sha256": evil},
           *({"path": "models/X.PcbLib", "sha256": sha, "steps": {s: evil}} for s in ("../../home/.profile", str(profile), "../.git/config", "startup.bat"))]
    _link(monkeypatch, tmp_path / "home", lib / "models" / "away")
    bad += [{"path": "models/away/Z.PcbLib", "sha256": evil}]
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    for rec in bad:
        try:
            lg.restore_files({"symbol": {"path": "models/New.SchLib", "sha256": sha}, "footprint": rec})
        except LG.LedgerError as e:
            assert "nothing was written" in str(e), e
        else:
            raise AssertionError(rec)
        assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before, rec
        # and an edited recipe or model beside a file the ledger names is looked for only there
        if rec.get("steps"):
            assert LG.side_drift(rec, lib / rec["path"]) == {}, rec
    # nothing but library files is copied: a plan's file, a recipe and a 3D model that are links to a private file
    assert DS._steps(lib, "models/X.PcbLib") == {f"models/{step}"}
    _link(monkeypatch, key, lib / "models" / step)
    assert DS._steps(lib, "models/X.PcbLib") == set()              # (what a table folder's --prune deletes)
    lg.snapshot_files(plan("models/X.PcbLib"))
    for n in ("models/L.SchLib", "models/X.PcbLib.ecadbuild"):
        _link(monkeypatch, key, lib / n)
    for f in (key, "../home/id_rsa", "models/L.SchLib", "models/X.PcbLib"):
        lg.snapshot_files(plan(f))
    assert b"PRIVATE KEY" not in held()
    (lib / "copy").mkdir()
    AN.copy_recipe(lib / "models" / "X.PcbLib", lib / "copy" / "X.PcbLib")
    assert not [p for p in (lib / "copy").rglob("*") if p.is_file() and "PRIVATE" in p.read_text(encoding="utf-8")]
    for name in ("../../home/id_rsa", str(key), "", "ab", sha.upper()):
        try:
            lg.get_bytes(name)
        except LG.LedgerError:
            continue
        raise AssertionError(name)


@lite
def test_a_3d_model_that_is_a_link_to_another_file_is_not_copied(tmp_path, monkeypatch):
    """A KiCad library whose X.3dshapes/A.step is a link to ~/.ssh/id_rsa: the export copied the key as a 3D model."""
    from ecadlib import kicad_export as KX
    key, _ = _home(tmp_path)
    shapes, real = tmp_path / "lib" / "X.3dshapes", tmp_path / "models" / "A_rev2.STEP"
    for f in (shapes, real.parent):
        f.mkdir(parents=True)
    real.write_text("ISO-10303-21;", encoding="utf-8")
    find = lambda n: KX._local_model("X.3dshapes/A.step", n, [tmp_path / "lib"])
    for name, target, used in (("A.step", key, False), ("B.stp", key, False), ("C.step", real, True), ("D.STP", real, True)):
        _link(monkeypatch, target, shapes / name)
        assert find(name[0] + ".step") == (shapes / name if used else None), name


@lite
def test_a_workspace_with_a_link_out_of_it_is_not_opened(tmp_path, monkeypatch):
    """A project somebody sent can hold an ecadlib-work whose librarian/bom/triage.md is a link to ~/.profile: the first
    look at the parts list was written there. An assistant's read whose page-01.png is a link to a key gave it the key."""
    from ecadlib import app, firstrun as FR, kicad_menu as KM
    tmp_path = tmp_path.resolve()
    key, profile = _home(tmp_path)
    monkeypatch.setenv("ECADLIB_WORKSPACE", "")

    def refused(open_it, link, target):
        try:
            open_it()
        except ValueError as e:
            assert str(link) in str(e) and str(target) in str(e) and "delete" in e.hint, (str(e), e.hint)
        else:
            raise AssertionError(f"opened: {link}")
    away = {"librarian/bom/triage.md": profile, "librarian/bom/datasheet/assistant/U1/page-01.png": key, "footprints": key.parent,
            "ecadlib.toml": key}
    for n, (rel, target) in enumerate(away.items()):
        ws = tmp_path / f"project{n}" / "ecadlib-work"
        (ws / rel).parent.mkdir(parents=True)
        _link(monkeypatch, target, ws / rel)
        refused(lambda: app.Workspace(ws), ws / rel, target)
    for folder, rel in (("ecadlib_workspace", "reports"), ("out", "librarian")):      # `ecadlib librarian bom.csv` in the project
        proj = tmp_path / folder
        (proj / folder).mkdir(parents=True)
        _link(monkeypatch, key.parent, proj / folder / rel)
        refused(lambda: FR.default_out("librarian", "bom.csv", start=proj), proj / folder / rel, key.parent)
    for n, (rel, target) in enumerate({"ecadlib-work/altium_menu_ui.log": profile, "ecadlib/ecadlib.pretty": key.parent}.items()):
        proj = tmp_path / f"board{n}"                                                  # the window in KiCad
        (proj / rel).parent.mkdir(parents=True)
        _link(monkeypatch, target, proj / rel)
        res = KM.run_job(tmp_path / f"job{n}", "queue", str(proj / "board.kicad_pcb"), opener=False)
        assert res["status"] == "error" and str(proj / rel) in res["message"] and "delete the link" in res["fix"], res
    assert sorted(p.name for p in key.parent.iterdir()) == [".profile", "id_rsa"] and profile.read_text() == "# mine"
    # the person's own: a link within the workspace, one beside ecadlib's folders, and the whole workspace a link
    ws = tmp_path / "mine"
    for d in ("librarian/bom", "venv/bin"):
        (ws / d).mkdir(parents=True)
    (ws / "librarian" / "part.step").write_text("ISO-10303-21;", encoding="utf-8")
    _link(monkeypatch, ws / "librarian" / "part.step", ws / "librarian" / "bom" / "part.step")
    _link(monkeypatch, key, ws / "venv" / "bin" / "python")
    _link(monkeypatch, ws, tmp_path / "linked")
    assert app.Workspace(tmp_path / "linked").root == ws.resolve() and (ws / "uploads").is_dir()


@lite
def test_models_beside_the_plans_folder_are_held_and_approved_as_before(tmp_path):
    """`altium365 plan --models ../altium_models`: the person's own models lie outside the plan's folder. A changed one is
    held; ecadlib does not write there, says so, and `part approve` releases the change."""
    import shutil
    from ecadlib import change_cli as CC, change_gate as CG, ledger as LG
    from tests.test_change_control import demo, item, items_of, write_symbol
    _, lib = demo()
    plan = tmp_path / "out" / "altium365" / "plan.json"
    plan.parent.mkdir(parents=True)
    shutil.copytree(lib / "models", tmp_path / "out" / "altium_models")
    items = [i for i in items_of(lib / "plan.json") if i["name"] in ("CAP-0402-100nF", "RES-0603-10k")]
    for i in items:
        i["footprint"].pop("kicad_mod", None)
        for half in ("symbol", "footprint"):
            i[half]["file"] = i[half]["file"].replace("models/", "../altium_models/", 1)
    guard = lambda: CG.publish_guard(plan, items, "altium365", log=lambda *a, **k: None)[0]
    CG.write_plan(plan, items)
    assert guard() == {"CAP-0402-100nF": None, "RES-0603-10k": None}
    write_symbol(plan.parent, item(items, "CAP-0402-100nF"), [("1", "A", "passive"), ("2", "B", "passive")])
    f = plan.parent / item(items, "CAP-0402-100nF")["symbol"]["file"]
    edited = f.read_bytes()
    try:
        guard()
    except LG.LedgerError as e:
        assert str(f.resolve()) in str(e) and "ecadlib part approve" in e.hint, (str(e), e.hint)
    else:
        raise AssertionError("the changed symbol went through")
    assert f.read_bytes() == edited
    [res] = CC.approve(plan, ["CAP-0402-100nF"], who="Ann <ann@example.com>", comment="pins named")
    assert res["result"] == "released" and res["revision"] == 2, res
    items = items_of(plan)
    assert guard() == {"CAP-0402-100nF": None, "RES-0603-10k": None} and f.read_bytes() == edited


@lite
def test_a_command_that_is_printed_can_be_pasted(tmp_path):
    """ecadlib prints commands to copy, and a file or folder in them may have its name from somebody else: pasted into a
    shell, a folder called `board $(touch HIT)` ran its own name. (With a blank in it the command never worked.)"""
    from ecadlib import altium365 as A3, altium_menu as AM, firstrun as FR, kicad_pcm as PCM, ws_status as WS
    from ecadlib.cliutil import shell_word
    proj = tmp_path / "board $(touch HIT)"
    ws, bom, here = proj / "ecadlib-work", proj / "bom.csv", shell_word(proj)
    ws.mkdir(parents=True)
    bom.write_text("Designator,Value\nR1,10k\n", encoding="utf-8")
    assert f"`ecadlib librarian {shell_word(bom)} -o " in FR.preflight("release-check", [str(bom)])[1]
    for do, said in ((lambda: PCM.check_export_folder(proj, "lib", None), f"`ecadlib kicad-export PLAN -o {here}` again"),
                     (lambda: PCM.build(proj, tmp_path / "out"), f"`ecadlib kicad-export PLAN -o {here}` first"),
                     (lambda: AM.install_menu_bar(proj), f"`ecadlib altium-menu build --out {here} --win-dir "),
                     (lambda: A3.main(["push", str(proj / "p.json")]), f"altium365 plan BOM -o {shell_word(proj / 'p.json')}`")):
        if said.startswith("`ecadlib altium-menu") and os.name == "nt":
            continue                           # said only where the menu is written for a Windows computer from another
        try:
            do()
        except (ValueError, OSError, SystemExit) as e:
            assert said in str(e), (said, str(e))
        else:
            raise AssertionError(f"nothing was refused: {said}")
    said = WS.render(WS.status(ws), shown=str(ws))
    assert f"ecadlib librarian BOM.csv -o {shell_word(f'{ws}/librarian/board')} " in said, said
    plan = ws / "librarian" / "bom" / "plan.json"
    plan.parent.mkdir(parents=True)
    plan.write_text(json.dumps([{"name": "AO3401A", "status": "held", "change": {"state": "held", "base": 1, "summary": "mpn"}}]),
                    encoding="utf-8")
    said = WS.render(WS.status(ws), shown=str(ws))
    assert f"ecadlib review --workspace {shell_word(ws)} " in said and f"ecadlib part status {shell_word(plan)} " in said, said
    if os.name != "nt":                        # a real shell, with an `ecadlib` that does nothing
        (tmp_path / "bin").mkdir()
        (tmp_path / "bin" / "ecadlib").write_text("#!/bin/sh\n", encoding="utf-8")
        (tmp_path / "bin" / "ecadlib").chmod(0o755)
        lines = [line for line in said.splitlines() if line.strip().startswith("ecadlib ")]
        r = subprocess.run(["sh", "-e", "-c", "\n".join(lines)], cwd=tmp_path, capture_output=True, text=True,
                           env={"PATH": f"{tmp_path / 'bin'}{os.pathsep}/usr/bin{os.pathsep}/bin"})
        assert len(lines) == 2 and r.returncode == 0 and not r.stderr and not (tmp_path / "HIT").exists(), (lines, r)
