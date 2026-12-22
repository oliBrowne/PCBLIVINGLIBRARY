"""A part the librarian holds, or never checked, reaches no library, package or workspace by a side door (review
2026-12-21: SEC-22, U5, REL-12). Every test has the held part B130LAW (only the BOM says which package it has) beside
the released RES-0603-10k, made by a real offline librarian run."""
import contextlib, io, json, os, shutil
from pathlib import Path

from ecadlib.cliutil import shell_word
from tests.fixtures_lite import lite

LIBS = Path(__file__).resolve().parent / "fixtures/e2e/kicad/kicad-footprints"
HEAD = "Designator,Quantity,Value,Footprint,Manufacturer,MPN,Description\n"
GOOD = "R1,1,10k,R_0603_1608Metric,Yageo,RC0603FR-0710KL,RES 10K OHM 1% 1/10W 0603\n"
HELD = "D1,1,B130LAW,SOD-323,Diodes Inc,B130LAW,Schottky diode 30V 1A\n"
RELEASED, HOLDS = "RES-0603-10k", "B130LAW"


def _quiet(fn, *a, **k):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            got = fn(*a, **k)
        except SystemExit as e:
            got = e.code
    return got, out.getvalue()


def _workspace(root, run=True, bom=HEAD + GOOD + HELD):
    from ecadlib.app import Workspace
    ws = Workspace(root, [str(LIBS)], providers=[], offline=True)
    rel = ws.save_upload("board.csv", bom.encode())
    if run:
        _quiet(ws.librarian_run, rel, ["standard"])
        got = {i["name"]: i["status"] for i in _items(_folder(ws, rel) / "plan.json")}
        assert got == {RELEASED: "ready", HOLDS: "held"}, got        # what every test here rests on
    return ws, rel


def _folder(ws, rel):
    return ws._librarian_dir(ws._bom_path(rel))


def _items(plan):
    return json.loads(Path(plan).read_text(encoding="utf-8"))


def _refused(fn, *a, **k):
    try:
        _quiet(fn, *a, **k)
    except ValueError as e:
        return str(e)
    raise AssertionError(f"{getattr(fn, '__name__', fn)} was not refused")


class _Nexar:
    """An empty Altium 365 workspace in this process (no address to reach): what was uploaded and released to it."""
    made = []

    def __init__(self, token):
        self.uploaded, self.released = [], []
        self.made.append(self)

    def release_defs(self, ws):
        return {}

    def find(self, ws, name):
        return None

    find_model = lambda self, *a: None

    def folder(self, ws, path):
        return f"folder:{path}"

    folder_id = folder

    def upload(self, path):
        self.uploaded.append(Path(path).name)
        return f"file-{len(self.uploaded)}"

    def release(self, inp):
        self.released.append(inp["componentItemName"])
        return None


def _names(folder, *words):
    """The files under folder whose name has one of these words in it."""
    return sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*")
                  if p.is_file() and any(w in p.name for w in words))


# ------------------------------------------------------------------ SEC-22: the app pushes only what the librarian released
@lite
def test_sec22_a_bom_the_librarian_never_checked_is_not_pushed(tmp_path, monkeypatch):
    from ecadlib import altium365 as A, app, mcp_server as M
    monkeypatch.setattr(A, "Nexar", _Nexar)
    _Nexar.made.clear()
    monkeypatch.setattr(app, "_nexar_token", lambda: "t")
    ws, bom = _workspace(tmp_path / "ws", run=False)
    (ws.root / "ecadlib.toml").write_text('[altium365]\nworkspace = "https://acme.365.altium.com"\n', encoding="utf-8")
    _quiet(ws.triage, bom)
    for kind, name in (("SchLib", "Resistor"), ("PcbLib", "R_0603_1608Metric"), ("SchLib", "B130LAW"), ("PcbLib", "SOD-323")):
        f = ws.models / kind / f"{name}.{kind}"                # files of the right names are not a release check
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    for call in ((ws.altium365_plan, bom), (ws.altium365_push, bom, "", True), (ws.altium365_push, bom, "", False)):
        why = _refused(*call)
        assert "the librarian has not run for it" in why and "Run the librarian first" in why, why
    r = M.handle(ws, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                      "params": {"name": "altium365_push", "arguments": {"bom": bom}}})["result"]
    assert r["isError"] and "the librarian has not run for it" in r["content"][0]["text"], r    # an assistant's too
    assert not _Nexar.made and not list((ws.root / "altium365").glob("*"))

    _quiet(ws.librarian_run, bom, ["standard"])                # checked now: the released part goes, the held one stays
    assert {i["name"]: i["status"] for i in ws.altium365_plan(bom)["items"]} == {RELEASED: "ready", HOLDS: "held"}
    for dry in (True, False):
        got = {r["name"]: r["action"] for r in _quiet(ws.altium365_push, bom, "", dry)[0]["results"]}
        assert got == {RELEASED: "release", HOLDS: "skip"}, got
    [nx] = _Nexar.made
    assert nx.released == [RELEASED] and not [n for n in nx.uploaded if "B130LAW" in n or "SOD-323" in n], vars(nx)


@lite
def test_sec22_altium_files_step_builds_only_what_the_librarian_released(tmp_path):
    ws, bom = _workspace(tmp_path / "ws", run=False)
    _quiet(ws.triage, bom)
    assert "the librarian has not run for it" in _refused(ws.build_altium_models, bom)
    assert not _names(ws.models, ".PcbLib", ".SchLib")   # nothing written: none of it was checked
    _quiet(ws.librarian_run, bom, ["standard"])
    r = _quiet(ws.build_altium_models, bom)[0]
    assert r["footprints"] == ["R_0603_1608Metric"] and (ws.models / "PcbLib/R_0603_1608Metric.PcbLib").is_file(), r


@lite
def test_sec22_altium_files_step_leaves_a_held_part_s_footprint_out(tmp_path):
    """The held part's footprint is in the person's KiCad library too (the step converts those)."""
    lib = tmp_path / "kicad" / "Mine.pretty"
    lib.mkdir(parents=True)
    src = next(LIBS.rglob("R_0603_1608Metric.kicad_mod")).read_text(encoding="utf-8")
    (lib / "SOD-323.kicad_mod").write_text(src.replace("R_0603_1608Metric", "SOD-323"), encoding="utf-8")
    from ecadlib.app import Workspace
    ws = Workspace(tmp_path / "ws", [str(LIBS), str(lib.parent)], providers=[], offline=True)
    bom = ws.save_upload("board.csv", (HEAD + GOOD + HELD).encode())
    _quiet(ws.librarian_run, bom, ["standard"])
    st = {i["name"]: i for i in _items(_folder(ws, bom) / "plan.json")}
    assert st[RELEASED]["status"] == "ready" and st[HOLDS]["status"] == "held", st
    r = _quiet(ws.build_altium_models, bom)[0]
    assert r["footprints"] == ["R_0603_1608Metric"], r
    assert [s for s in r["skipped"] if s.startswith("SOD-323") and "B130LAW is held" in s], r["skipped"]
    assert not _names(ws.models, "SOD-323"), _names(ws.models, "SOD-323")


# ------------------------------------------------------------------ U5: altium-pkg on a run's folder
def saved_in_altium(folder):
    """The libraries under this folder as if Altium had saved them: no record of ecadlib's beside them, and the same
    streams in another layout (one free sector more)."""
    for f in list(Path(folder).rglob("*")):
        if f.suffix in (".SchLib", ".PcbLib"):
            f.write_bytes(f.read_bytes() + bytes(512))
        elif f.suffix in (".ecadbuild", ".ecadstate"):
            f.unlink()


def _libs(folder):
    return sorted(p.name for p in Path(folder).rglob("*") if p.suffix in (".SchLib", ".PcbLib"))


def _cli(*a):
    from ecadlib import cli
    return _quiet(cli.main, [str(x) for x in a])


GOOD_LIBS, HELD_FILES = ["R_0603_1608Metric.PcbLib", "Resistor.SchLib"], ("B130LAW", "SOD-323")


def _package_has_only_the_released(out, text, code=0):
    assert code == 0, text
    assert _libs(out) == GOOD_LIBS and not _names(out, *HELD_FILES), _names(out, *HELD_FILES)
    for f in ("ecadlib.LibPkg", "ecadlib_Install.pas", "ecadlib_build.txt"):      # what Altium installs or rebuilds
        assert not any(w in (Path(out) / f).read_text(encoding="cp1252") for w in HELD_FILES), f
    assert "B130LAW" in text and "Only the BOM says which package" in text, text   # said, with the reason
    left = json.loads((Path(out) / "altium_pkg.json").read_text(encoding="utf-8"))["left_out"]
    assert [x["name"] for x in left] == [HOLDS] and "only this BOM says which package" in left[0]["why"][0], left


@lite
def test_u5_altium_pkg_of_a_run_folder_packs_what_its_plan_would(tmp_path):
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    code, text = _cli("altium-pkg", run / "plan.json", "--out", tmp_path / "plan")
    _package_has_only_the_released(tmp_path / "plan", text, code)
    same = lambda d: sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file())
    shutil.copytree(run / "models", tmp_path / "copy")
    # the run's folder, its models/, a folder in there, a package made from it, a copy whose plan is named: all the same
    for n, (src, *more) in enumerate(((run,), (run / "models",), (run / "models/PcbLib",), (tmp_path / "plan",),
                                      (tmp_path / "copy", "--plan", run / "plan.json"))):
        out = tmp_path / f"folder{n}"
        code, text = _cli("altium-pkg", src, "--out", out, *more)
        _package_has_only_the_released(out, text, code)
        assert same(out) == same(tmp_path / "plan"), (src, same(out))              # the DbLib too
        assert "is what is packed" in text and str(run / "plan.json") in text.replace("\n", ""), text


@lite
def test_u5_an_altium365_plan_near_a_runs_files_does_not_make_them_your_own(tmp_path):
    """A plan of another BOM in the run's models/, or in the project folder above the run, packed the held files too."""
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    other = [{"name": "X1", "symbol": {"ref": "X", "file": None}, "footprint": {"ref": "Y", "file": None}, "status": "ready"}]
    for n, at in enumerate((run / "models/plan.json", run.parent / "plan.json", ws.root / "plan.json")):
        at.write_text(json.dumps(other), encoding="utf-8")
        code, text = _cli("altium-pkg", run / "models", "--out", tmp_path / f"p{n}")
        _package_has_only_the_released(tmp_path / f"p{n}", text, code)


@lite
def test_u5_a_folder_with_a_runs_files_in_it_is_refused_and_the_plan_named(tmp_path):
    from ecadlib import altium_lib as AL
    ws, bom = _workspace(tmp_path / "ws")
    run, mine = _folder(ws, bom), tmp_path / "mine"
    (mine / "SchLib").mkdir(parents=True)
    AL.write_schlib(mine / "SchLib/Mine.SchLib", [AL.resistor_symbol()])
    saved_in_altium(mine)
    assert _cli("altium-pkg", mine, "--out", tmp_path / "ok")[0] == 0 and _libs(tmp_path / "ok") == ["Mine.SchLib"]
    srcs = [run.parent, ws.root]                                      # a folder of runs, the workspace
    try:
        (mine / "PcbLib").symlink_to(run / "models/PcbLib", target_is_directory=True)
        srcs += [mine] if any((mine / "PcbLib").glob("*.PcbLib")) and _libs(mine) != ["Mine.SchLib"] else []
    except OSError:
        pass                                                          # (Windows without the right to make links)
    for src in srcs:
        for more in ((), ("--unchecked",)):
            code, text = _cli("altium-pkg", src, "--out", tmp_path / "no", *more)
            assert code == 2 and "leave only through its own plan.json" in text and str(run / "plan.json") in text, text
            assert not (tmp_path / "no").exists()


@lite
def test_u5_a_part_held_after_it_was_delivered_is_not_called_left_out(tmp_path):
    """Its row and libraries stay in the package, as taking them out is the person's decision: said once, in those words."""
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    out = tmp_path / "pkg"
    _cli("altium-pkg", run, "--out", out)
    r = _cli("approve", run / "plan.json", "reject", "--part", RELEASED, "-m", "wrong size", "--user", "Ann <a@x.com>")
    assert {i["name"]: i["status"] for i in _items(run / "plan.json")} == {RELEASED: "awaiting_approval", HOLDS: "held"}, r
    code, text = _cli("altium-pkg", run, "--out", out)
    rep = json.loads((out / "altium_pkg.json").read_text(encoding="utf-8"))
    assert [x["name"] for x in rep["held_in_library"]] == [RELEASED] and _libs(out) == GOOD_LIBS, rep["held_in_library"]
    assert [x["name"] for x in rep["left_out"]] == [HOLDS], rep["left_out"]
    assert "the version delivered before is still in" in text and f"left out  {RELEASED}" not in text, text


@lite
def test_u5_what_stays_has_its_next_step(tmp_path):
    """A part waiting for sign-off passed the release check: another check is not what it waits for."""
    ws, bom = _workspace(tmp_path / "ws", run=False)
    (ws.root / "ecadlib.toml").write_text("[release.approvals]\nrequired = 1\n", encoding="utf-8")
    _quiet(ws.librarian_run, bom, ["standard"])
    run = _folder(ws, bom)
    plan = run / "plan.json"
    assert {i["name"]: i["status"] for i in _items(plan)} == {RELEASED: "awaiting_approval", HOLDS: "held"}
    code, text = _cli("altium-pkg", run, "--out", tmp_path / "a")
    assert code == 2 and "1 held, 1 waiting for sign-off" in text and "release-check" not in text, text
    assert f"ecadlib approve {shell_word(plan)} status" in text and f"ecadlib review {shell_word(plan)}" in text, text
    code, text = _cli("altium-native", "write", run / "models", "--out", tmp_path / "b")
    assert f"{RELEASED} is held: Waiting for sign-off" in text and f"ecadlib approve {shell_word(plan)} status" in text, text
    ws, bom = _workspace(tmp_path / "ws2")
    plan = _folder(ws, bom) / "plan.json"
    for cmd in (("altium-pkg", plan, "--out", tmp_path / "c"), ("altium-native", "write", plan.parent)):
        code, text = _cli(*cmd)                                       # some parts go: the step for the others is named too
        assert code == 0 and f"ecadlib review {shell_word(plan)}" in text and "ecadlib approve" not in text, (cmd, text)


@lite
def test_u5_a_package_made_before_this_fix_is_cleaned_of_held_parts(tmp_path):
    """The held libraries an older ecadlib copied into --out are not listed when it is packed again from the plan."""
    ws, bom = _workspace(tmp_path / "ws")
    run, out = _folder(ws, bom), tmp_path / "pkg"
    shutil.copytree(run / "models", out / "models")
    code, text = _cli("altium-pkg", run / "plan.json", "--out", out)
    assert code == 0, text
    for f in ("ecadlib.LibPkg", "ecadlib_Install.pas", "ecadlib_build.txt"):
        s = (out / f).read_text(encoding="utf-8-sig" if f.endswith(".txt") else "cp1252")
        assert not any(w in s for w in HELD_FILES), (f, s)
    assert (out / "ecadlib.LibPkg").read_text(encoding="cp1252").count("DocumentPath=") == 2


@lite
def test_u5_a_run_with_every_part_held_packs_nothing(tmp_path):
    from ecadlib.app import Workspace
    ws = Workspace(tmp_path / "ws", [str(LIBS)], providers=[], offline=True)
    bom = ws.save_upload("board.csv", (HEAD + HELD).encode())
    _quiet(ws.librarian_run, bom, ["standard"])
    for src in (_folder(ws, bom), _folder(ws, bom) / "models"):
        code, text = _cli("altium-pkg", src, "--out", tmp_path / "pkg")
        assert code == 2 and "no part is released yet (B130LAW: 1 held)" in text, (code, text)
        assert not _names(tmp_path / "pkg", *HELD_FILES), _names(tmp_path / "pkg", *HELD_FILES)


@lite
def test_u5_a_library_of_your_own_in_a_runs_folder_is_named_not_packed(tmp_path):
    from ecadlib import altium_lib as AL
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    AL.write_schlib(run / "models/SchLib/Mine.SchLib", [AL.resistor_symbol()])
    for src in (run, run / "models"):
        out = tmp_path / f"pkg_{src.name}"
        code, text = _cli("altium-pkg", src, "--out", out)
        assert code == 0 and _libs(out) == GOOD_LIBS and "Mine.SchLib" in text, (code, text)


@lite
def test_u5_the_librarian_says_its_models_folder_has_held_parts_too(tmp_path):
    from ecadlib import librarian as L
    says = lambda *items: next(ln for ln in _quiet(L.print_result, list(items), tmp_path, ())[1].splitlines() if "models/" in ln)
    ready = {"name": RELEASED, "status": "ready"}
    line = says(ready, {"name": HOLDS, "status": "held", "hold_reasons": ["x"]})
    assert "held parts' too" in line and "hand on the plan" in line, line
    assert "held" not in says(ready), says(ready)
    text = _cli("demo", "-o", tmp_path / "demo")[1]                          # 3 ready, 4 held
    assert [ln for ln in text.splitlines() if "models/" in ln and ln.endswith("held parts' too")], text


@lite
def test_u5_a_plain_folder_of_your_own_libraries_is_packed_as_before(tmp_path):
    from ecadlib import altium_lib as AL
    own = tmp_path / "own"
    (own / "SchLib").mkdir(parents=True)
    AL.write_schlib(own / "SchLib/B130LAW.SchLib", [AL.resistor_symbol()])         # (no plan here: names mean nothing)
    saved_in_altium(own)
    code, text = _cli("altium-pkg", own, "--out", tmp_path / "pkg")
    rep = json.loads((tmp_path / "pkg/altium_pkg.json").read_text(encoding="utf-8"))
    assert code == 0 and rep["documents"] == ["SchLib\\B130LAW.SchLib"] and not rep["left_out"], (code, text, rep)


# ------------------------------------------------------------------ REL-12: a run's files leave only through its own plan
WS = "https://acme.365.altium.com"


def _a365(tmp_path, ws, bom, *models):
    """`ecadlib altium365 plan BOM --models ...` -> (plan path, {part: item}, output)."""
    plan = tmp_path / "a365/plan.json"
    text = _cli("altium365", "plan", ws._bom_path(bom), *[x for m in models for x in ("--models", m)], "-o", plan)[1]
    return plan, {i["name"]: i for i in _items(plan)}, text


def _pushed(plan):
    """What a dry run and then a real push of the plan release: {part: action}, the same in both."""
    import os
    from ecadlib import altium365 as A
    was, A.Nexar, token, got = A.Nexar, _Nexar, os.environ.get("NEXAR_TOKEN"), []
    os.environ["NEXAR_TOKEN"] = "t"
    try:
        for more in (("--dry-run",), ()):
            rep = Path(plan).parent / "push.json"
            rep.unlink(missing_ok=True)
            code, text = _cli("altium365", "push", plan, "--workspace", WS, "-o", rep, *more)
            got.append({r["name"]: r["action"] for r in json.loads(rep.read_text(encoding="utf-8"))} if rep.is_file() else text)
    finally:
        A.Nexar = was
        os.environ.pop("NEXAR_TOKEN") if token is None else os.environ.update(NEXAR_TOKEN=token)
    assert got[0] == got[1], got
    return got[0]


def _old_plan(at, run, models, items=None):
    """A plan as `altium365 plan` wrote it up to 0.4.1: `ready` as soon as the files are there, no word about a check."""
    import os
    keep = ("name", "folder", "description", "comment", "parameters", "cleared", "symbol", "footprint")
    out = []
    for it in items or _items(run / "plan.json"):
        it = {k: it[k] for k in keep if k in it}
        for half in ("symbol", "footprint"):
            f = Path(models) / Path(it[half]["file"]).relative_to("models")
            it[half] = {"ref": it[half]["ref"], "file": Path(os.path.relpath(f, Path(at).parent)).as_posix()}
        out.append(dict(it, status="ready"))
    Path(at).parent.mkdir(parents=True, exist_ok=True)
    Path(at).write_text(json.dumps(out), encoding="utf-8")
    return Path(at)


def _ways_out(plan, to):
    """Every command that hands a plan's parts on -> {command: (exit code, output, the names of what it wrote)}."""
    import sqlite3
    got = {}
    for cmd, out in (("dblib-sync", "--to"), ("kicad-export", "-o"), ("altium-pkg", "--out"), ("kicad-dblib", "-o"),
                     ("export-parts", "-o")):
        d = Path(to) / (cmd + (".csv" if cmd == "export-parts" else ""))
        code, text = _cli(cmd, plan, out, d, *(["--offline"] if cmd == "kicad-export" else []))
        names = " ".join(_names(d, "0603", *HELD_FILES)) if d.is_dir() else d.read_text(encoding="utf-8") if d.is_file() else ""
        for db in d.glob("*.sqlite") if d.is_dir() else ():
            con = sqlite3.connect(db)
            names += "\n".join(con.iterdump())
            con.close()
        got[cmd] = code, text, names
    return got


def _held_everywhere(plan, to, goes=()):
    assert _pushed(plan) == {i["name"]: "release" if i["name"] in goes else "skip" for i in _items(plan) if i["name"]}
    for cmd, (code, text, names) in _ways_out(plan, to).items():
        went = any(w in names for w in HELD_FILES), "0603" in names
        assert went == (HOLDS in goes, RELEASED in goes), (cmd, code, names, text)


@lite
def test_rel12_altium365_plan_on_a_runs_files_names_the_runs_own_plan(tmp_path):
    ws, bom = _workspace(tmp_path / "ws")
    run, out = _folder(ws, bom), tmp_path / "a365/plan.json"
    _cli("altium-pkg", run, "--out", tmp_path / "pkg")
    shutil.copytree(tmp_path / "pkg", tmp_path / "old")              # as an older ecadlib named what it packed
    rep = json.loads((tmp_path / "pkg/altium_pkg.json").read_text(encoding="utf-8"))
    (tmp_path / "old/altium_pkg.json").write_text(json.dumps(dict(rep, source=str(run / "models"))), encoding="utf-8")
    for models in (run / "models", run, tmp_path / "pkg", tmp_path / "old"):
        code, text = _cli("altium365", "plan", ws._bom_path(bom), "--models", models, "-o", out)
        assert code == 2 and f"push that plan: ecadlib altium365 push {shell_word(run / 'plan.json')}" in text, (models, text)
        assert not out.exists()
    assert _pushed(run / "plan.json") == {RELEASED: "release", HOLDS: "skip"}      # every released part is in that plan


@lite
def test_rel12_a_plan_an_older_ecadlib_wrote_is_held_on_every_way_out(tmp_path):
    """On a run's files, a package of it, a copy of its models/ (the plan beside or in it) or the web page's old
    altium_models/: `ready` only said that the files are there. The held part and the released one alike."""
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    _cli("altium-pkg", run, "--out", tmp_path / "pkg")
    shutil.copytree(run / "models", tmp_path / "copy")
    shutil.copytree(run / "models", tmp_path / "p1/models")
    shutil.copytree(run / "models", ws.models, dirs_exist_ok=True)
    good = [i for i in _items(run / "plan.json") if i["name"] == RELEASED]
    for n, (at, models, items) in enumerate((
            (tmp_path / "a/plan.json", run / "models", None), (tmp_path / "b/plan.json", tmp_path / "pkg", good),
            (tmp_path / "c/plan.json", tmp_path / "copy", None), (tmp_path / "copy/plan.json", tmp_path / "copy", None),
            (tmp_path / "p1/plan.json", tmp_path / "p1/models", None), (ws.root / "altium365/plan_board.json", ws.models, None))):
        _held_everywhere(_old_plan(at, run, models, items), tmp_path / f"out{n}")
        code, text = _cli("release-check", at)                       # a check of the files does not say who released them
        assert code == 2 and not [i for i in _items(at) if i["status"] == "ready"], (at, text)
        _held_everywhere(at, tmp_path / f"again{n}")


@lite
def test_rel12_a_person_releases_such_a_part_by_name_and_on_record(tmp_path):
    """With the command the refusal prints, typed as it stands."""
    import shlex
    ws, bom = _workspace(tmp_path / "ws")
    shutil.copytree(_folder(ws, bom) / "models", tmp_path / "copy")
    plan, items, text = _a365(tmp_path, ws, bom, tmp_path / "copy")
    assert {i["status"] for i in items.values()} == {"held"} and "0 with models, 2 held" in text, text
    assert _pushed(plan) == {RELEASED: "skip", HOLDS: "skip"} and "--unchecked" not in text
    [line] = [ln for ln in text.splitlines() if "ecadlib release-check " in ln]
    cmd = [w.strip('"') for w in shlex.split(line[line.index("ecadlib release-check "):line.rindex(")")], posix=os.name != "nt")]
    assert cmd[:4] == ["ecadlib", "release-check", str(plan), f"--allow={HOLDS}"], cmd
    code, said = _cli(*cmd[1:], "--user", "Ann <a@x.com>")
    assert {i["name"]: i["status"] for i in _items(plan)} == {RELEASED: "held", HOLDS: "ready"}, said
    _held_everywhere(plan, tmp_path / "out", goes=[HOLDS])           # that part alone, on every way out
    line = [json.loads(ln) for ln in (plan.parent / "library.ledger.jsonl").read_text(encoding="utf-8").splitlines()
            if "release_anyway" in ln]
    assert [(e["part"], e["by"]) for e in line] == [(HOLDS, "Ann <a@x.com>")] and line[0]["reason"], line
    # an older plan, never checked again: the same words release it the first time
    old = _old_plan(tmp_path / "old/plan.json", _folder(ws, bom), tmp_path / "copy")
    _cli("release-check", old, "--allow", RELEASED, "--reason", "compared with the datasheet", "--user", "Ann <a@x.com>")
    assert _pushed(old) == {RELEASED: "release", HOLDS: "skip"}


@lite
def test_rel12_another_plan_kept_in_the_runs_folder_does_not_speak_for_the_run(tmp_path):
    """A copy of plan.json, or an old `altium365 plan`: a person rejected the part since, and only plan.json knows."""
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    shutil.copy(run / "plan.json", run / "plan_before.json")
    _old_plan(run / "a365.json", run, run / "models")
    _cli("approve", run / "plan.json", "reject", "--part", RELEASED, "-m", "wrong size", "--user", "Ann <a@x.com>")
    for name in ("plan_before.json", "a365.json"):
        assert "leave only through the run's own plan" in _pushed(run / name), name
        for cmd, (code, text, names) in _ways_out(run / name, tmp_path / name).items():
            assert code == 2 and str(run / "plan.json") in text and not names, (cmd, code, text, names)
    assert _pushed(run / "plan.json") == {RELEASED: "skip", HOLDS: "skip"}
    (run / "plan.json").unlink()                                      # renamed: the one plan the run has is its own
    assert _pushed(run / "plan_before.json")[RELEASED] == "release"


@lite
def test_rel12_a_librarians_plan_is_not_written_over(tmp_path):
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    _cli("release-check", run / "plan.json", "--allow", HOLDS, "--reason", "land measured", "--user", "Ann <a@x.com>")
    shutil.copy(run / "plan.json", tmp_path / "mine.json")
    before = (run / "plan.json").read_bytes()
    for out in (run / "plan.json", run, tmp_path / "mine.json"):
        code, text = _cli("altium365", "plan", ws._bom_path(bom), "-o", out)
        assert code == 2 and "a librarian run's plan" in text and "-o" in text, (out, text)
    code, text = _cli("altium365", "push", run / "plan.json", "--workspace", WS, "--dry-run", "-o", run / "plan.json")
    assert code == 2 and "a librarian run's plan" in text, text
    assert (run / "plan.json").read_bytes() == before == (tmp_path / "mine.json").read_bytes()
    # an older ecadlib wrote over it: its parts are nobody's until the librarian runs again
    old = _old_plan(run / "plan.json", run, run / "models")
    assert _pushed(old) == {RELEASED: "skip", HOLDS: "skip"}
    text = _cli("altium365", "push", old, "--workspace", WS, "--dry-run", "-o", tmp_path / "r.json")[1]
    assert "run the librarian on the BOM again" in text, text
    _quiet(ws.librarian_run, bom, ["standard"])
    assert _pushed(old)[RELEASED] == "release"


@lite
def test_rel12_plans_that_point_at_each_other_are_answered(tmp_path):
    """Two old `altium365 plan` files, each on the folder the other lies in: "maximum recursion depth exceeded"."""
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    for a, b in (("a", "b"), ("b", "a")):
        shutil.copytree(run / "models", tmp_path / a / "models")
        _old_plan(tmp_path / a / "plan.json", run, tmp_path / b / "models")
    _held_everywhere(tmp_path / "a/plan.json", tmp_path / "out")
    code, text = _cli("altium-pkg", tmp_path / "a", "--out", tmp_path / "pkg")
    assert code == 2 and "their library is not known" in text and "recursion" not in text, text


@lite
def test_rel12_a_librarians_plan_goes_as_before_whatever_lies_beside_it(tmp_path):
    """A library checked out from git without its librarian_state.json, a run folder that was moved, one behind a link."""
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    assert all("librarian" in i for i in _items(run / "plan.json"))   # what tells the librarian's parts from others
    shutil.copytree(run, tmp_path / "moved")
    shutil.copytree(run, tmp_path / "clone")
    (tmp_path / "clone/librarian_state.json").unlink()
    dirs = [tmp_path / "moved", tmp_path / "clone"]
    try:
        (tmp_path / "link").symlink_to(run, target_is_directory=True)
        dirs.append(tmp_path / "link")
    except OSError:
        pass                                                          # (Windows without the right to make links)
    for n, d in enumerate(dirs):
        assert _pushed(d / "plan.json") == {RELEASED: "release", HOLDS: "skip"}, d
        code, text = _cli("altium-pkg", d / "models", "--out", tmp_path / f"pkg{n}")
        _package_has_only_the_released(tmp_path / f"pkg{n}", text, code)
        code, text = _cli("altium365", "plan", ws._bom_path(bom), "--models", d / "models", "-o", tmp_path / "x.json")
        assert code == 2 and "push that plan" in text, text


@lite
def test_a_held_part_with_no_name_does_not_keep_the_released_ones_in(tmp_path):
    """A BOM row that names nothing becomes a held part named "": every publisher then refused the whole plan (15 of 586
    real runs, 165 released parts). A part to publish still needs a name."""
    ws, bom = _workspace(tmp_path / "ws")
    plan = _folder(ws, bom) / "plan.json"
    blank = {"name": "", "status": "held", "hold_reasons": ["files: no symbol model (.SchLib)"], "parameters": [],
             "symbol": {"ref": "", "file": None}, "footprint": {"ref": "", "file": None}, "librarian": {}}
    plan.write_text(json.dumps(_items(plan) + [blank]), encoding="utf-8")
    _held_everywhere(plan, tmp_path / "ways", goes=[RELEASED])
    plan.write_text(json.dumps(_items(plan)[:-1] + [dict(blank, status="ready", hold_reasons=[])]), encoding="utf-8")
    for cmd, (code, text, names) in _ways_out(plan, tmp_path / "no").items():
        assert code == 2 and not names, (cmd, code, names, text)


@lite
def test_rel12_a_run_whose_plan_cannot_be_read_is_not_passed_over(tmp_path):
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    (run / "plan.json").write_text("[{", encoding="utf-8")
    out = tmp_path / "a365/plan.json"
    code, text = _cli("altium365", "plan", ws._bom_path(bom), "--models", run / "models", "-o", out)
    assert code == 2 and str(run / "plan.json") in text and not out.exists(), (code, text)
    code, text = _cli("altium-pkg", run / "models", "--out", tmp_path / "pkg")
    assert code == 2 and "not a librarian plan" in text and not _libs(tmp_path / "pkg"), (code, text)


@lite
def test_rel12_a_bare_copy_of_a_runs_libraries_is_still_not_your_own(tmp_path):
    """Only the .SchLib / .PcbLib files taken out of models/ (a sort by type in Explorer), without the record beside each:
    the held part went out with them. The file itself says that ecadlib wrote it: Altium lays a library out another way."""
    from ecadlib import held_out as HO
    ws, bom = _workspace(tmp_path / "ws")
    bare = tmp_path / "bare"
    for f in [*(_folder(ws, bom) / "models").rglob("*.SchLib"), *(_folder(ws, bom) / "models").rglob("*.PcbLib")]:
        (bare / f.parent.name).mkdir(parents=True, exist_ok=True)
        shutil.copy(f, bare / f.parent.name)
    plan, items, text = _a365(tmp_path, ws, bom, bare)
    assert {i["status"] for i in items.values()} == {"held"} and "ecadlib release-check" in text, text
    _held_everywhere(plan, tmp_path / "ways")
    code, text = _cli("altium-pkg", bare, "--out", tmp_path / "pkg")
    assert code == 2 and "--plan PLAN" in text and not (tmp_path / "pkg").exists(), text
    f = bare / "SchLib/B130LAW.SchLib"
    assert HO.ecadlib_wrote(f)
    for other in (b"", b"no library", f.read_bytes()[:700], f.read_bytes() + bytes(512)):      # (asked again: no old answer)
        f.write_bytes(other)
        assert not HO.ecadlib_wrote(f), other[:20]


@lite
def test_rel12_your_own_libraries_plan_as_before(tmp_path):
    """No librarian run: files of the right names are your word for them, as documented (the release check still runs)."""
    from ecadlib import altium_lib as AL
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    own = tmp_path / "own"
    for f in list((run / "models").rglob("*.SchLib")) + list((run / "models").rglob("*.PcbLib")):
        (own / f.parent.name).mkdir(parents=True, exist_ok=True)
        shutil.copy(f, own / f.parent.name / f.name)
    saved_in_altium(own)
    plan, items, text = _a365(tmp_path, ws, bom, own)
    assert {i["status"] for i in items.values()} == {"ready"} and "2 with models, 0 need Altium models" in text, text
    # an `altium365 plan` file above the folder is not a librarian run either: planning again gives the same
    shutil.copy(plan, tmp_path / "plan.json")
    assert {i["status"] for i in _a365(tmp_path, ws, bom, own)[1].values()} == {"ready"}


@lite
def test_u5_your_own_libraries_beside_a_plan_are_packed_as_before(tmp_path):
    """A folder of your own below a run's: the plan does not know them and ecadlib did not write them."""
    from ecadlib import altium_lib as AL
    ws, bom = _workspace(tmp_path / "ws")
    own = _folder(ws, bom) / "mine"
    (own / "SchLib").mkdir(parents=True)
    AL.write_schlib(own / "SchLib/Mine.SchLib", [AL.resistor_symbol()])
    saved_in_altium(own)
    code, text = _cli("altium-pkg", own, "--out", tmp_path / "pkg")
    assert code == 0 and _libs(tmp_path / "pkg") == ["Mine.SchLib"], (code, text)


@lite
def test_rel12_a_plan_json_the_librarian_did_not_write_changes_nothing(tmp_path):
    """Another tool's plan.json in the project folder above your own libraries, or your own `altium365 plan` beside them."""
    ws, bom = _workspace(tmp_path / "ws")
    proj, models = tmp_path / "proj", _folder(ws, bom) / "models"
    bom = ws.save_upload("one.csv", (HEAD + GOOD).encode())
    for f in (models / "SchLib/Resistor.SchLib", models / "PcbLib/R_0603_1608Metric.PcbLib"):
        (proj / "lib" / f.parent.name).mkdir(parents=True)
        shutil.copy(f, proj / "lib" / f.parent.name)
    saved_in_altium(proj)
    shutil.copy(proj / "lib/SchLib/Resistor.SchLib", proj / "lib/SchLib/Mine.SchLib")
    for text in ('{"steps": [1]}', '["buy parts"]', "null", "{not json", "[" * 100000,
                 '[{"name": "Phase 1", "symbol": "x", "footprint": 3, "status": "done"}]'):
        (proj / "plan.json").write_text(text, encoding="utf-8")
        plan, items, said = _a365(tmp_path, ws, bom, proj / "lib")
        assert [i["status"] for i in items.values()] == ["ready"], (text[:40], said)
        code, said = _cli("dblib-sync", plan, "--to", tmp_path / "db")
        assert not code and _names(tmp_path / "db", "0603"), (text[:40], said)
        shutil.rmtree(tmp_path / "db")
    plan, *_ = _a365(tmp_path, ws, bom, proj / "lib")
    shutil.copy(proj / "plan.json", tmp_path / "phases.json")
    for theirs in (tmp_path / "phases.json", plan):      # both are lists of named things: the folder is packed, all of it
        shutil.copy(theirs, proj / "plan.json")
        out = tmp_path / f"pkg_{theirs.stem}"
        code, said = _cli("altium-pkg", proj, "--out", out)
        assert code == 0 and _libs(out) == ["Mine.SchLib", *GOOD_LIBS], (theirs, _libs(out), said)


# ------------------------------------------------------------------ other doors found in the same review
@lite
def test_altium_native_write_on_a_run_leaves_held_parts_out(tmp_path):
    """The script it writes has Altium rebuild and save every library in the list."""
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    for folder, out in ((run / "models", None), (run, None), (run / "models", tmp_path / "script")):
        code, text = _cli("altium-native", "write", folder, *(["--out", out] if out else []))
        build = (Path(out or folder) / "ecadlib_build.txt").read_text(encoding="utf-8-sig")
        assert code == 0 and "Resistor.SchLib" in build and not any(w in build for w in HELD_FILES), (text, build[:400])
        assert "B130LAW is held" in text, text
    _cli("altium-pkg", run, "--out", tmp_path / "pkg")                       # a package of the run: as it was made
    text = _cli("altium-native", "write", tmp_path / "pkg", "--rebuild-all")[1]
    assert "left out" not in text and "2 libraries" in text, text
    shutil.copytree(run / "models", tmp_path / "copy")                       # a library folder that is no run: all of it
    _cli("altium-native", "write", tmp_path / "copy")
    assert "B130LAW" in (tmp_path / "copy/ecadlib_build.txt").read_text(encoding="utf-8-sig")


@lite
def test_altium_files_step_says_how_the_parts_themselves_go(tmp_path):
    """altium-pkg and `altium365 plan` do not take altium_models/: the page and the tool's answer say what does. A land the
    rules renamed in the plan (IPC-7351 names) is still the released part's."""
    from ecadlib import mcp_server as M
    ws, bom = _workspace(tmp_path / "ws", run=False)
    (ws.root / "ecadlib.toml").write_text('[naming]\nfootprint = "ipc7351"\n', encoding="utf-8")
    _quiet(ws.librarian_run, bom, ["standard"])
    [land] = {i["footprint"]["ref"] for i in _items(_folder(ws, bom) / "plan.json") if i["status"] == "ready"}
    assert land != "R_0603_1608Metric", land
    r = M.call_tool(ws, "build_altium_models", {"bom": bom})
    assert r["footprints"] == ["R_0603_1608Metric"] and "export the DbLib or push to Altium 365" in r["next"], r
    page = (Path(M.__file__).parent / "ui/static/index.html").read_text(encoding="utf-8")
    assert "esc(r.next)" in page and "to place the parts, use Export DbLib or Altium 365" in page
    assert "exist" not in next(t for t in M.TOOLS if t["name"] == "altium365_plan")["description"]


# ------------------------------------------------------------------ released before, fails the release check now (review 6, B)
URL, WHY_NOW = "https://mine.365.altium.com", "parity: F.Cu copper extent: KiCad 1 / Altium 2"


def _fails_now(monkeypatch):
    from ecadlib import release_check as RC
    monkeypatch.setattr(RC, "publish_problems", lambda *a, **k: [WHY_NOW])


def _in_365(tmp_path, monkeypatch):
    """A workspace whose one part is released in Altium 365: (it, its BOM, the cloud)."""
    from ecadlib import altium365 as A
    from tests.test_change_control import FakeA365

    class Cloud(FakeA365):
        def update_params(self, cid, params, note, replace=False):
            self.calls.append(("update_params", cid))
            return cid
    (tmp_path / "ecadlib.toml").write_text(f'[altium365]\nworkspace = "{URL}"\n', encoding="utf-8")
    ws, rel = _workspace(tmp_path, run=False, bom=HEAD + GOOD)
    _quiet(ws.librarian_run, rel, ["standard"])
    cloud = Cloud()
    monkeypatch.setattr(A, "Nexar", type("Nexar", (), {"__new__": lambda cls, *a: cloud}))
    monkeypatch.setenv("NEXAR_TOKEN", "t")
    first = _quiet(ws.altium365_push, rel, URL, dry_run=False)[0]
    assert [r["action"] for r in first["results"]] == ["release"], first
    cloud.calls.clear()
    return ws, rel, cloud


@lite
def test_a_part_altium_365_has_that_fails_the_check_now_is_not_called_up_to_date(tmp_path, monkeypatch):
    from ecadlib import altium365 as A
    ws, rel, cloud = _in_365(tmp_path, monkeypatch)
    _fails_now(monkeypatch)
    got = _quiet(ws.altium365_push, rel, URL, dry_run=False)[0]["results"][0]
    assert got["action"] == "skip" and WHY_NOW in got["detail"] and "still in the workspace" in got["still_there"], got
    assert "still in the workspace" in " ".join(A.explain(got))
    ask = _quiet(ws.altium365_question, rel, URL)[0]
    assert not ask["parts"] and not ask["there"], ask
    assert WHY_NOW in ask["left_out"][0]["why"] and "still in the workspace" in ask["left_out"][0]["why"], ask
    assert not cloud.calls


@lite
def test_a_part_altium_365_has_that_fails_the_check_now_gets_no_parameters(tmp_path, monkeypatch):
    from ecadlib import altium365 as A
    ws, rel, cloud = _in_365(tmp_path, monkeypatch)
    plan = _folder(ws, rel) / "plan.json"
    items = _items(plan)
    items[0]["parameters"].append({"name": "Shelf", "value": "A7"})
    would = A.push(json.loads(json.dumps(items)), cloud, URL, folder=plan.parent, rehearse=[])
    assert would[0]["action"] == "update_parameters", would             # what it gets while it passes
    _fails_now(monkeypatch)
    got = A.push(items, cloud, URL, folder=plan.parent)
    assert got[0]["action"] == "skip" and not cloud.calls, (got, cloud.calls)


@lite
def test_review_names_a_ready_part_that_fails_the_check_now(tmp_path, monkeypatch):
    """`ecadlib review PLAN` is what every export and sync names for a part it leaves out, so it says something of each one,
    also of a part plan.json still calls ready (a newer ecadlib checks more)."""
    from ecadlib import review_cli as RV
    ws, rel = _workspace(tmp_path, run=False, bom=HEAD + GOOD)
    _quiet(ws.librarian_run, rel, ["standard"])
    plan = _folder(ws, rel) / "plan.json"
    before = plan.read_bytes()
    code, text = _quiet(RV.main, [str(plan), "--yes"])
    assert code == 0 and "Nothing is held" in text, text
    _fails_now(monkeypatch)
    code, text = _quiet(RV.main, [str(plan), "--yes"])
    assert code == 2 and RELEASED in text and "Nothing is held" not in text and "ecadlib release-check" in text, text
    assert plan.read_bytes() == before                                  # --yes only prints


@lite
def test_review_names_the_way_for_a_part_that_waits_for_sign_off(tmp_path):
    from ecadlib import approvals as AP, review_cli as RV
    ws, rel = _workspace(tmp_path, run=False, bom=HEAD + GOOD)
    _quiet(ws.librarian_run, rel, ["standard"])
    plan = _folder(ws, rel) / "plan.json"
    _quiet(AP.main, [str(plan), "reject", "--part", RELEASED, "-m", "wrong land", "--user", "Ann <a@x.com>"])
    code, text = _quiet(RV.main, [str(plan), "--yes"])
    assert code == 0 and "ecadlib approve" in text and " status" in text, text


@lite
def test_native_build_of_a_copy_says_that_nothing_says_what_is_released(tmp_path):
    from ecadlib import altium_dblib_sync as DS, altium_native as AN
    ws, rel = _workspace(tmp_path / "ws")
    run = _folder(ws, rel)
    shutil.copytree(run / "models", tmp_path / "copy")
    _quiet(DS.sync, run / "plan.json", tmp_path / "db")
    for folder, said in ((tmp_path / "copy", True), (tmp_path / "db", False), (run / "models", False)):
        code, text = _quiet(AN.main, ["write", str(folder)])
        assert code == 0 and ("nothing says which" in text) == said, (folder, text)


@lite
def test_a_kicad_package_names_what_stays_out_and_is_never_empty(tmp_path):
    """Review 6 (B, F5): `ecadlib kicad-pcm PLAN` left held parts out without a word, and with every part held it wrote a
    package with nothing in it, exit code 0."""
    from ecadlib import kicad_pcm as PCM
    ws, rel = _workspace(tmp_path / "ws")
    plan = _folder(ws, rel) / "plan.json"
    code, text = _quiet(PCM.main, [str(plan), "-o", str(tmp_path / "z")])
    assert code in (None, 0) and "left out" in text and HOLDS in text and "ecadlib review" in text, text
    ws, rel = _workspace(tmp_path / "held", run=False, bom=HEAD + HELD)
    _quiet(ws.librarian_run, rel, ["standard"])
    plan, z = _folder(ws, rel) / "plan.json", tmp_path / "z2"
    said = _refused(PCM.build, plan, z)
    assert "nothing to package" in said and HOLDS in said and not list(z.glob("*.zip")), said
    code, text = _quiet(PCM.main, [str(plan), "-o", str(z)])
    assert code not in (None, 0) and "nothing to package" in text and "ecadlib review" in text and not list(z.glob("*.zip")), text


@lite
def test_a_part_waiting_for_sign_off_gets_its_own_next_step(tmp_path):
    """Review 6 (B, F6): the export named `ecadlib review` for it, which had no question about it."""
    from ecadlib import altium_dblib_sync as DS, approvals as AP, kicad_export as KX, kicad_pcm as PCM
    ws, rel = _workspace(tmp_path / "ws", run=False, bom=HEAD + GOOD)
    _quiet(ws.librarian_run, rel, ["standard"])
    plan = _folder(ws, rel) / "plan.json"
    _quiet(AP.main, [str(plan), "reject", "--part", RELEASED, "-m", "wrong land", "--user", "Ann <a@x.com>"])
    for main, to in ((KX.main, "-o"), (PCM.main, "-o"), (DS.main, "--to")):
        text = _quiet(main, [str(plan), to, str(tmp_path / main.__module__)])[1]
        assert f"ecadlib approve {shell_word(plan)} status" in text and "ecadlib review" not in text, (main.__module__, text)
