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
    for f in own.rglob("*"):
        if f.suffix in (".ecadbuild", ".ecadstate"):
            f.unlink()                                                             # made in Altium, not by ecadlib
    code, text = _cli("altium-pkg", own, "--out", tmp_path / "pkg")
    rep = json.loads((tmp_path / "pkg/altium_pkg.json").read_text(encoding="utf-8"))
    assert code == 0 and rep["documents"] == ["SchLib\\B130LAW.SchLib"] and not rep["left_out"], (code, text, rep)


# ------------------------------------------------------------------ REL-12: an Altium 365 plan on a run's models
# R2 is held (the BOM names two values) and uses the released R1's symbol and land: every file it needs may go, it may not
SHARED = "R2,1,22k,R_0603_1608Metric,Yageo,RC0603FR-0722KL,RES 47K OHM 1% 1/10W 0603\n"


def _a365(tmp_path, ws, bom, *models):
    """`ecadlib altium365 plan BOM --models ...` -> (plan path, {part: item}, output)."""
    plan = tmp_path / "a365/plan.json"
    text = _cli("altium365", "plan", ws._bom_path(bom), *[x for m in models for x in ("--models", m)], "-o", plan)[1]
    return plan, {i["name"]: i for i in _items(plan)}, text


def _pushed(plan, *extra):
    rep = plan.parent / "push.json"
    _cli("altium365", "push", plan, "--workspace", "https://acme.365.altium.com", "--dry-run", "-o", rep, *extra)
    return {r["name"]: r["action"] for r in json.loads(rep.read_text(encoding="utf-8"))}


def _move_pad(run, mm):
    """Pad 1 of the released land moved by hand, in the Altium and the KiCad file alike."""
    import re
    from ecadlib import altium_lib as AL, stdparts as SP
    land = AL.footprint_from_kicad(SP.build("R_0603_1608Metric")[0])
    land["pads"][0]["x"] -= mm
    AL.write_pcblib(run / "models/PcbLib/R_0603_1608Metric.PcbLib", [land])
    for k in (run / "models").rglob("R_0603_1608Metric.kicad_mod"):
        k.write_text(re.sub(r'(\(pad "1"[^(]*\(at )(-[\d.]+)', lambda m: f"{m[1]}{float(m[2]) - mm:.3f}",
                            k.read_text(encoding="utf-8"), count=1), encoding="utf-8")


@lite
def test_rel12_an_altium365_plan_on_a_runs_models_holds_what_the_run_holds(tmp_path):
    ws, bom = _workspace(tmp_path / "ws")
    plan, items, text = _a365(tmp_path, ws, bom, _folder(ws, bom) / "models")
    assert {n: i["status"] for n, i in items.items()} == {RELEASED: "ready", HOLDS: "held"}, items
    assert "1 with models, 1 held, 0 need Altium models" in text and "Only the BOM says which package" in text, text
    why = items[HOLDS]["hold_reasons"]
    assert len(why) == 1 and "the librarian run librarian/board@csv holds this part" in why[0], why
    assert _pushed(plan) == {RELEASED: "release", HOLDS: "skip"}
    # every other way out of that plan, and the release check run on it again
    _cli("release-check", plan)
    assert {i["name"]: i["status"] for i in _items(plan)} == {RELEASED: "ready", HOLDS: "held"}
    for cmd, out in (("dblib-sync", "--to"), ("kicad-export", "-o"), ("altium-pkg", "--out")):
        d = tmp_path / cmd
        _cli(cmd, plan, out, d, *(["--offline"] if cmd == "kicad-export" else []))
        assert _names(d, "0603") and not _names(d, *HELD_FILES), (cmd, _names(d, *HELD_FILES))
    _cli("export-parts", plan, "-o", tmp_path / "parts.csv", "--format", "csv")
    assert "RC0603FR" in (tmp_path / "parts.csv").read_text() and HOLDS not in (tmp_path / "parts.csv").read_text()
    # a person can still say "release anyway", on the record
    _cli("release-check", plan, "--allow", HOLDS, "--reason", "land compared with the datasheet", "--user", "Ann <a@x.com>")
    assert _pushed(plan) == {RELEASED: "release", HOLDS: "release"}


@lite
def test_rel12_a_plan_written_before_this_fix_is_held_when_it_is_published(tmp_path):
    ws, bom = _workspace(tmp_path / "ws")
    plan, items, _ = _a365(tmp_path, ws, bom, _folder(ws, bom) / "models")
    old = _items(plan)
    for it in old:                                       # as `altium365 plan` wrote it: ready when the files are there
        it["status"] = "ready"
        it.pop("verify", None), it.pop("hold_reasons", None)
    for cmd, out in (("push", None), ("dblib-sync", "--to"), ("kicad-export", "-o"), ("altium-pkg", "--out")):
        plan.write_text(json.dumps(old), encoding="utf-8")
        if cmd == "push":
            assert _pushed(plan) == {RELEASED: "release", HOLDS: "skip"}
            continue
        d = tmp_path / cmd
        _cli(cmd, plan, out, d, *(["--offline"] if cmd == "kicad-export" else []))
        assert _names(d, "0603") and not _names(d, *HELD_FILES), (cmd, _names(d, *HELD_FILES))


@lite
def test_rel12_a_part_the_run_never_checked_is_held_on_its_files(tmp_path):
    ws, bom = _workspace(tmp_path / "ws")
    other = ws.save_upload("other.csv", (HEAD + GOOD + SHARED).encode())
    plan, items, text = _a365(tmp_path, ws, other, _folder(ws, bom) / "models")
    assert items[RELEASED]["status"] == "ready", items
    [new] = [i for n, i in items.items() if n != RELEASED]
    assert new["status"] == "held" and "has not checked this part" in new["hold_reasons"][0], new
    assert _pushed(plan)[new["name"]] == "skip"


@lite
def test_rel12_a_package_of_the_run_is_judged_by_the_run_too(tmp_path):
    """altium-pkg's folder has only released files, but a held part can need nothing else (a generic resistor)."""
    from ecadlib.app import Workspace
    ws = Workspace(tmp_path / "ws", [str(LIBS)], providers=[], offline=True)
    bom = ws.save_upload("board.csv", (HEAD + GOOD + SHARED).encode())
    _quiet(ws.librarian_run, bom, ["standard"])
    st = {i["name"]: i["status"] for i in _items(_folder(ws, bom) / "plan.json")}
    [held] = [n for n in st if n != RELEASED]
    assert st == {RELEASED: "ready", held: "held"}, st
    _cli("altium-pkg", _folder(ws, bom) / "plan.json", "--out", tmp_path / "pkg")
    for models in (_folder(ws, bom) / "models", tmp_path / "pkg"):
        plan, items, _ = _a365(tmp_path, ws, bom, models)
        assert {n: i["status"] for n, i in items.items()} == st, (models, items)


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
    (own / "SchLib/Mine.SchLib.ecadbuild").unlink()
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


@lite
def test_rel12_an_edit_the_run_has_not_settled_is_held_on_its_files(tmp_path):
    """A released land moved by hand in both tools' files passes the release check; the run's change control holds it."""
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    for moved, says in ((0, "ready"), (0.07, "held")):                       # saved again as it was, then changed
        _move_pad(run, moved)
        plan, items, text = _a365(tmp_path, ws, bom, run / "models")
        assert items[RELEASED]["status"] == says, (moved, items[RELEASED], text)
    assert "change control: an edit not yet settled" in items[RELEASED]["hold_reasons"][0], items[RELEASED]
    assert _pushed(plan) == {RELEASED: "skip", HOLDS: "skip"}


@lite
def test_rel12_one_run_does_not_release_another_runs_file_of_the_same_name(tmp_path):
    """The symbol is found in one run, the land in the other: the part goes only on the land its release was for."""
    ws, bom = _workspace(tmp_path / "ws")
    run, other = _folder(ws, bom), tmp_path / "other"
    shutil.copytree(run, other)
    (other / "models/SchLib/Resistor.SchLib").unlink()
    for moved, says in ((None, "ready"), (0.07, "held")):
        if moved:
            _move_pad(other, moved)
        plan, items, text = _a365(tmp_path, ws, bom, other / "models", run / "models")
        assert Path(items[RELEASED]["footprint"]["file"]).parts[1] == "other", items[RELEASED]
        assert items[RELEASED]["status"] == says, (moved, items[RELEASED], text)


@lite
def test_rel12_a_run_whose_plan_cannot_be_read_is_not_passed_over(tmp_path):
    ws, bom = _workspace(tmp_path / "ws")
    run = _folder(ws, bom)
    (run / "plan.json").write_text("[{", encoding="utf-8")
    out = tmp_path / "a365/plan.json"
    code, text = _cli("altium365", "plan", ws._bom_path(bom), "--models", run / "models", "-o", out)
    assert code == 2 and "what this librarian run holds cannot be read" in text and not out.exists(), (code, text)


@lite
def test_rel12_a_copy_of_a_runs_models_needs_the_words_unchecked(tmp_path):
    """Nothing says which run a copy is from, so what that run held is not known: as altium-pkg refuses such a folder."""
    ws, bom = _workspace(tmp_path / "ws")
    shutil.copytree(_folder(ws, bom) / "models", tmp_path / "copy")
    _cli("dblib-sync", _folder(ws, bom) / "plan.json", "--to", tmp_path / "db")
    for models in (tmp_path / "copy", tmp_path / "db"):
        plan, items, text = _a365(tmp_path, ws, bom, models)
        used = [i for i in items.values() if i["symbol"]["file"] or i["footprint"]["file"]]
        assert used and not [i for i in items.values() if i["status"] == "ready"], items
        assert "nothing says which librarian run" in used[0]["hold_reasons"][0] and "--unchecked" in text, (used, text)
        assert "release" not in _pushed(plan).values()
        shutil.copy(plan, models / "plan.json")                               # (an `altium365 plan` file is no run)
        assert not [i for i in _a365(tmp_path, ws, bom, models)[1].values() if i["status"] == "ready"]
        (models / "plan.json").unlink()
    _cli("altium365", "plan", ws._bom_path(bom), "--models", tmp_path / "copy", "-o", plan, "--unchecked")
    assert _pushed(plan) == {RELEASED: "release", HOLDS: "release"}           # said so: as they are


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
    shutil.copytree(run / "models", tmp_path / "copy")                       # a library folder that is no run: all of it
    _cli("altium-native", "write", tmp_path / "copy")
    assert "B130LAW" in (tmp_path / "copy/ecadlib_build.txt").read_text(encoding="utf-8-sig")
