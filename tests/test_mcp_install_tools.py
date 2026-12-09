"""MCP kicad_install and altium_dblib_sync: the library reaches KiCad and an Altium DbLib folder without the command
line, and only on the person's yes on the ecadlib page (confirm.ask_install). A dry run writes nothing outside the
workspace; a real run writes only what the dry run listed.
    python3 -m tests.run_all test_mcp_install_tools"""
import json, os, re
from pathlib import Path

from ecadlib import confirm as CF, kicad_export as KX, mcp_server as M, sexpr
from ecadlib.app import Workspace
from tests.fixtures_lite import confirmed_call, lite, person_confirms

SYM = ('(sym_lib_table\n  (version 7)\n  (lib (name "Device")(type "KiCad")(uri "${KICAD9_SYMBOL_DIR}/Device.kicad_sym")'
       '(options "")(descr ""))\n)\n')
FP = ('(fp_lib_table\n  (version 7)\n  (lib (name "Resistor_SMD")(type "KiCad")(uri "${KICAD9_FOOTPRINT_DIR}/Resistor_SMD.pretty")'
      '(options "")(descr ""))\n)\n')
BOM = "uploads/b.csv"


def _home(tmp_path, monkeypatch):
    """A temp HOME with KiCad 9's settings folder in it (its own tables and settings) -> that folder."""
    home = tmp_path / "home"
    cfg = home / ".config" / "kicad" / "9.0"
    cfg.mkdir(parents=True)
    (cfg / "sym-lib-table").write_text(SYM)
    (cfg / "fp-lib-table").write_text(FP)
    (cfg / "kicad_common.json").write_text(json.dumps({"environment": {"vars": {"OTHER": "/x"}}}))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("KICAD_CONFIG_HOME", str(home / ".config" / "kicad"))
    return cfg


def _ws(tmp_path, items=None):
    """A workspace with a BOM and the librarian's plan for it -> (Workspace, plan folder)."""
    ws = Workspace(tmp_path / "ws", offline=True)
    (ws.root / "uploads").mkdir(parents=True, exist_ok=True)
    (ws.root / BOM).write_text("Designator,MPN\nR1,X\n")
    d = ws.root / "librarian" / ws._key(ws.root / BOM)
    d.mkdir(parents=True)
    (d / "plan.json").write_text(json.dumps(items or []))
    return ws, d


def _lib_name(ws):
    key = ws._key(ws.root / BOM)
    return KX.libname("ecadlib_" + (re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_") or "bom"))


def _fake_export(ws, monkeypatch):
    """export_kicad (tested on its own) as a one-part library in kicad/<BOM>/, so these tests run without a build."""
    name = _lib_name(ws)

    def export(bom, install=False, for_install=False):
        to = ws.root / "kicad" / ws._key(ws.root / BOM)
        (to / f"{name}.pretty").mkdir(parents=True, exist_ok=True)
        (to / f"{name}.kicad_sym").write_text('(kicad_symbol_lib\n\t(version 20231120)\n\t(generator "ecadlib")\n)\n')
        (to / f"{name}.pretty" / "R.kicad_mod").write_text('(footprint "R"\n\t(version 20240108)\n)\n')
        return {"folder": ws.rel(to), "library": name, "written": 1, "parts": ["R1"], "held": [], "errors": [],
                "warnings": []}
    monkeypatch.setattr(ws, "export_kicad", export)
    return name


def _snapshot(*roots, skip=()):
    out = {}
    skip = [Path(s).resolve() for s in skip]          # macOS: tmp_path is under /var, the workspace's root under /private/var
    for r in roots:
        for d, _, files in os.walk(Path(r).resolve()):
            for f in files:
                p = Path(d) / f
                if not any(p == s or s in p.parents for s in skip):
                    out[str(p)] = p.read_bytes()
    return out


def _rows(p):
    return [(str(sexpr.first(l, "name")[1]), str(sexpr.first(l, "uri")[1]))
            for l in sexpr.find(sexpr.parse(Path(p).read_text()), "lib")]


@lite
def test_kicad_install_dry_run_lists_the_change_and_writes_nothing_outside_the_workspace(tmp_path, monkeypatch):
    cfg = _home(tmp_path, monkeypatch)
    ws, _ = _ws(tmp_path)
    name = _fake_export(ws, monkeypatch)
    before = _snapshot(tmp_path, os.environ["ECADLIB_HOME"], skip=(ws.root,))
    r = M.call_tool(ws, "kicad_install", {"bom": BOM})
    assert _snapshot(tmp_path, os.environ["ECADLIB_HOME"], skip=(ws.root,)) == before
    assert r["dry_run"] is True and r["library"] == name, r
    (k,) = r["kicad"]
    assert k["version"] == "9.0" and Path(k["config_dir"]) == cfg, k
    var = r["variable"]["name"]
    assert {(Path(e["table"]).name, e["name"], e["uri"]) for e in k["entries"]} == {
        ("sym-lib-table", name, f"${{{var}}}/{name}.kicad_sym"), ("fp-lib-table", name, f"${{{var}}}/{name}.pretty")}, k
    assert {Path(w["path"]).name for w in r["writes"]} == {"sym-lib-table", "fp-lib-table", "kicad_common.json"}, r
    assert all(w["backup_first"].endswith(".ecadlib-bak") for w in r["writes"]), r
    assert not CF.pending(ws.root)                       # a dry run asks nothing


@lite
def test_kicad_install_without_the_persons_yes_is_refused(tmp_path, monkeypatch):
    cfg = _home(tmp_path, monkeypatch)
    ws, _ = _ws(tmp_path)
    _fake_export(ws, monkeypatch)
    M.call_tool(ws, "kicad_install", {"bom": BOM})       # the dry run exports the library
    before = _snapshot(cfg)
    try:
        M.call_tool(ws, "kicad_install", {"bom": BOM, "dry_run": False})
        raise AssertionError("kicad_install wrote KiCad's settings on the assistant's word")
    except CF.NeedsPerson as e:
        assert "ecadlib page" in str(e) and e.request["kind"] == "install", e
    assert _snapshot(cfg) == before
    (r,) = CF.pending(ws.root)
    assert {Path(w).name for w in r["show"]["writes"]} == {"sym-lib-table", "fp-lib-table", "kicad_common.json"}, r
    assert "kicad_install" in CF.asks(r, "me") and any("sym-lib-table" in x for x in CF.describe(r))


@lite
def test_kicad_install_after_the_yes_writes_the_rows_and_the_variable(tmp_path, monkeypatch):
    cfg = _home(tmp_path, monkeypatch)
    ws, _ = _ws(tmp_path)
    name = _fake_export(ws, monkeypatch)
    dry = M.call_tool(ws, "kicad_install", {"bom": BOM})
    var = dry["variable"]["name"]
    r = confirmed_call(ws, "kicad_install", {"bom": BOM, "dry_run": False})
    assert r["dry_run"] is False and r["kicad"][0]["status"] == "installed", r
    assert _rows(cfg / "sym-lib-table") == [("Device", "${KICAD9_SYMBOL_DIR}/Device.kicad_sym"),
                                            (name, f"${{{var}}}/{name}.kicad_sym")]
    assert _rows(cfg / "fp-lib-table")[-1] == (name, f"${{{var}}}/{name}.pretty")
    vs = json.loads((cfg / "kicad_common.json").read_text())["environment"]["vars"]
    assert vs == {"OTHER": "/x", var: (ws.root / "kicad" / ws._key(ws.root / BOM)).resolve().as_posix()}, vs
    assert (cfg / "sym-lib-table.ecadlib-bak").read_text() == SYM          # the table as it was, kept
    # the yes was for that change, once: the next real run (uninstall) is asked again
    try:
        M.call_tool(ws, "kicad_install", {"bom": BOM, "dry_run": False, "uninstall": True})
        raise AssertionError("one yes ran twice")
    except CF.NeedsPerson:
        pass


@lite
def test_a_yes_for_one_change_does_not_write_another(tmp_path, monkeypatch):
    """KiCad's tables changed after the person said yes (a library added in KiCad): what would be written is not what
    they saw, so it is asked again and nothing is written."""
    cfg = _home(tmp_path, monkeypatch)
    ws, _ = _ws(tmp_path)
    _fake_export(ws, monkeypatch)
    M.call_tool(ws, "kicad_install", {"bom": BOM})
    try:
        M.call_tool(ws, "kicad_install", {"bom": BOM, "dry_run": False})
    except CF.NeedsPerson:
        person_confirms(ws.root)
    (cfg / "fp-lib-table").write_text(FP.replace("Resistor_SMD", "Capacitor_SMD"))
    before = _snapshot(cfg)
    try:
        M.call_tool(ws, "kicad_install", {"bom": BOM, "dry_run": False})
        raise AssertionError("a yes for another change wrote KiCad's tables")
    except CF.NeedsPerson:
        pass
    assert _snapshot(cfg) == before


def _dblib_ws(tmp_path):
    from tests.test_dblib_sync import _base_items, _models, _plan
    ws, d = _ws(tmp_path)
    _models(d)
    _plan(d, _base_items())
    return ws


@lite
def test_dblib_sync_dry_run_lists_the_parts_left_out_and_writes_nothing(tmp_path, monkeypatch):
    ws = _dblib_ws(tmp_path)
    to = tmp_path / "altium_lib"
    before = _snapshot(tmp_path, os.environ["ECADLIB_HOME"], skip=(ws.root,))
    r = M.call_tool(ws, "altium_dblib_sync", {"bom": BOM, "to": str(to)})
    assert _snapshot(tmp_path, os.environ["ECADLIB_HOME"], skip=(ws.root,)) == before and not to.exists()
    assert r["dry_run"] is True and not CF.pending(ws.root), r
    out = {x["name"]: x for x in r["left_out"]}
    assert out["X1"]["action"] == "held" and out["U9"]["action"] == "skipped" and out["U9"]["why"], r
    assert "ecadlib.DbLib" in r["would_write"] and "ecadlib.xlsx" in r["would_write"], r


@lite
def test_dblib_sync_writes_only_after_the_yes(tmp_path, monkeypatch):
    ws = _dblib_ws(tmp_path)
    to = tmp_path / "altium_lib"
    dry = M.call_tool(ws, "altium_dblib_sync", {"bom": BOM, "to": str(to)})
    try:
        M.call_tool(ws, "altium_dblib_sync", {"bom": BOM, "to": str(to), "dry_run": False})
        raise AssertionError("altium_dblib_sync wrote on the assistant's word")
    except CF.NeedsPerson as e:
        assert not to.exists()
        shown = e.request["show"]
        assert sorted(shown["writes"]) == sorted(str(to.resolve() / w) for w in dry["would_write"]), shown
        assert {x["name"] for x in shown["left_out"]} >= {"X1", "U9"}, shown
    person_confirms(ws.root)
    r = M.call_tool(ws, "altium_dblib_sync", {"bom": BOM, "to": str(to), "dry_run": False})
    assert r["dry_run"] is False and set(dry["would_write"]) <= set(r["written"]), r
    assert "not in the dry run" not in (r.get("warning") or ""), r
    assert (to / "ecadlib.DbLib").is_file() and {x["name"] for x in r["left_out"]} >= {"X1", "U9"}, r


def test_the_tools_ask_and_say_so():
    tools = {t["name"]: t for t in M.TOOLS}
    for n in ("kicad_install", "altium_dblib_sync"):
        a = tools[n]["annotations"]
        assert a["destructiveHint"] is True and a["readOnlyHint"] is False, a
        assert tools[n]["inputSchema"]["properties"]["dry_run"]["default"] is True
        assert n in M.CORE and n in M.INSTRUCTIONS
    assert tools["kicad_install"]["annotations"]["openWorldHint"] is True          # the export may fetch 3D models
    assert tools["altium_dblib_sync"]["annotations"]["openWorldHint"] is False


@lite
def test_dblib_sync_needs_an_absolute_folder(tmp_path):
    ws = _dblib_ws(tmp_path)
    for bad in ("relative/lib", ""):
        try:
            M.call_tool(ws, "altium_dblib_sync", {"bom": BOM, "to": bad})
            raise AssertionError(bad)
        except ValueError as e:
            assert "absolute path" in str(e), e
