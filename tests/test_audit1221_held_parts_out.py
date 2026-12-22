"""A part the librarian holds, or never checked, reaches no library, package or workspace by a side door (review
2026-12-21: SEC-22, U5, REL-12). Every test has the held part B130LAW (only the BOM says which package it has) beside
the released RES-0603-10k, made by a real offline librarian run."""
import contextlib, io, json, shutil
from pathlib import Path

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
    code, text = _cli("altium-pkg", run, "--out", tmp_path / "folder")
    _package_has_only_the_released(tmp_path / "folder", text, code)
    same = lambda d: sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file())
    assert same(tmp_path / "folder") == same(tmp_path / "plan")                    # the DbLib too


@lite
def test_u5_altium_pkg_of_a_runs_models_or_a_copy_of_them_leaves_held_parts_out(tmp_path):
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    code, text = _cli("altium-pkg", run / "models", "--out", tmp_path / "models")
    _package_has_only_the_released(tmp_path / "models", text, code)
    shutil.copytree(run / "models", tmp_path / "copy")
    code, text = _cli("altium-pkg", tmp_path / "copy", "--out", tmp_path / "pkg", "--plan", run / "plan.json")
    _package_has_only_the_released(tmp_path / "pkg", text, code)
    # packed again where they are: not listed, not rebuilt, and said (nothing of the person's is deleted)
    code, text = _cli("altium-pkg", tmp_path / "copy", "--out", tmp_path / "copy", "--plan", run / "plan.json")
    pkg = (tmp_path / "copy/ecadlib.LibPkg").read_text(encoding="cp1252")
    build = (tmp_path / "copy/ecadlib_build.txt").read_text(encoding="utf-8-sig")
    assert "Resistor.SchLib" in pkg and not any(w in pkg + build for w in HELD_FILES), pkg
    assert "B130LAW" in text and _names(tmp_path / "copy", "B130LAW.SchLib"), text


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
        assert code == 2 and "all 1 part(s) are held" in text and "B130LAW" in text, (code, text)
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
    text = _quiet(L.print_result, [{"name": HOLDS, "status": "held", "hold_reasons": ["x"]}], tmp_path, ())[1]
    line = next(ln for ln in text.splitlines() if "models/" in ln)
    assert "held ones too" in line and "hand on the plan" in line, line


@lite
def test_u5_a_plain_folder_of_your_own_libraries_is_packed_as_before(tmp_path):
    from ecadlib import altium_lib as AL
    own = tmp_path / "own"
    (own / "SchLib").mkdir(parents=True)
    AL.write_schlib(own / "SchLib/B130LAW.SchLib", [AL.resistor_symbol()])         # (no plan here: names mean nothing)
    for f in own.rglob("*"):
        if f.suffix in (".ecadbuild", ".ecadstate"):
            f.unlink()                                                             # made in Altium, not by ecadlib
    code, text = _cli("altium-pkg", own, "--out", tmp_path / "pkg")
    rep = json.loads((tmp_path / "pkg/altium_pkg.json").read_text(encoding="utf-8"))
    assert code == 0 and rep["documents"] == ["SchLib\\B130LAW.SchLib"] and not rep["left_out"], (code, text, rep)
