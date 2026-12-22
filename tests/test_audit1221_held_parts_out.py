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
