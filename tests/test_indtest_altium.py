"""Regression tests for the Altium bugs of the 2026-10-20 independent testing pass (T-ids in the comments). Run:
    python3 -m tests.test_indtest_altium"""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

from ecadlib import altium365 as A3, altium_dblib_sync as S, altium_lib as AL
from tests.fixtures_lite import lite, released_anyway, skip

ROOT = Path(__file__).parent.parent


def _models(d):
    (d / "models/SchLib").mkdir(parents=True, exist_ok=True)
    (d / "models/PcbLib").mkdir(parents=True, exist_ok=True)
    AL.write_schlib(d / "models/SchLib/Capacitor.SchLib", [AL.capacitor_symbol()])
    AL.write_schlib(d / "models/SchLib/Resistor.SchLib", [AL.resistor_symbol()])
    for n in ("R_0603_1608Metric", "C_0402_1005Metric"):
        spec = json.loads((ROOT / "ecadlib/package_specs" / f"{n}.json").read_text())
        AL.write_pcblib(d / f"models/PcbLib/{n}.PcbLib", [AL.footprint_from_spec(spec)[0]])


def _item(name, cat, sym, fp, **params):
    return {"name": name, "folder": f"Components/{cat}", "description": f"{name} desc", "comment": "=Value",
            "parameters": [{"name": k.replace("_", " "), "value": v} for k, v in params.items()], "status": "ready",
            "symbol": {"ref": sym, "file": f"models/SchLib/{sym}.SchLib"},
            "footprint": {"ref": fp, "file": f"models/PcbLib/{fp}.PcbLib"}, "hold_reasons": []}


def _wrong_0402(d):
    """The mistake: the 0603 resistor's footprint file copied over the 0402 capacitor's."""
    shutil.copyfile(d / "models/PcbLib/R_0603_1608Metric.PcbLib", d / "models/PcbLib/C_0402_1005Metric.PcbLib")


class _Nexar:
    """Just enough of the Nexar client for a first release: records uploads and releases."""
    def __init__(self):
        self.calls = []

    def release_defs(self, ws):
        return {}

    def find(self, ws, name):
        return None

    def find_model(self, ws, kind, name, folder):
        return None

    def folder_id(self, ws, path):
        return f"folder:{path}"

    def upload(self, p):
        self.calls.append(("upload", Path(p).name))
        return "file"

    def release(self, inp):
        self.calls.append(("release", inp["componentItemName"]))


# T003: altium365 push read back the model files before any upload, like dblib-sync
@lite
def test_push_refuses_a_footprint_file_holding_another_footprint(tmp_path):
    d = tmp_path
    _models(d)
    _wrong_0402(d)
    items = released_anyway([_item("CAP-0402-100nF", "Capacitors", "Capacitor", "C_0402_1005Metric", Value="100nF")], d)
    for it in items:
        for k in ("symbol", "footprint"):
            it[k]["file"] = str(d / it[k]["file"])
    nx = _Nexar()
    res = A3.push(items, nx, "https://acme.365.altium.com")
    assert res[0]["action"] in ("error", "skip") and ("holds ['R_0603_1608Metric'], not 'C_0402_1005Metric'" in res[0]["detail"]
                                                      or "(it holds 'R_0603_1608Metric')" in res[0]["detail"]), res
    assert nx.calls == [], nx.calls                       # nothing uploaded, nothing released
    dry = A3.push(items, None, "https://acme.365.altium.com", dry_run=True)
    assert dry[0]["action"] in ("error", "skip"), dry


# T004: a part dblib-sync refuses (read-back) gets no released revision 1; the fixed file is the first release
@lite
def test_refused_first_sync_releases_nothing_and_the_fix_syncs(tmp_path, monkeypatch):
    from ecadlib import ledger as LG
    d = tmp_path
    monkeypatch.setenv("ECADLIB_HOME", d / "home")
    _models(d)
    good = (d / "models/PcbLib/C_0402_1005Metric.PcbLib").read_bytes()
    _wrong_0402(d)
    items = released_anyway([_item("CAP-0402-100nF", "Capacitors", "Capacitor", "C_0402_1005Metric", Value="100nF")], d)
    (d / "plan.json").write_text(json.dumps(items, indent=1))
    r = S.sync(d / "plan.json", d / "lib")["results"][0]
    assert r["action"] == "held" and "(it holds 'R_0603_1608Metric')" in r["detail"], r   # the release check holds it
    assert not LG.Ledger(d).head("CAP-0402-100nF")       # no released revision for the refused file
    (d / "models/PcbLib/C_0402_1005Metric.PcbLib").write_bytes(good)      # the fix
    (d / "plan.json").write_text(json.dumps(items, indent=1))
    r = S.sync(d / "plan.json", d / "lib")["results"][0]
    assert r["action"] == "added", r
    assert (d / "models/PcbLib/C_0402_1005Metric.PcbLib").read_bytes() == good
    assert LG.Ledger(d).head("CAP-0402-100nF")["revision"] == 1


def _exit_code(fn):
    try:
        fn()
    except SystemExit as e:
        return e.code
    return 0


# T006: dblib-sync --prune with a plan.json of {} or [] refuses (exit 2) instead of deleting the whole library
@lite
def test_prune_with_a_damaged_plan_keeps_the_library(tmp_path, monkeypatch):
    import contextlib, io
    d = tmp_path
    monkeypatch.setenv("ECADLIB_HOME", d / "home")
    _models(d)
    items = released_anyway([_item("CAP-0402-100nF", "Capacitors", "Capacitor", "C_0402_1005Metric", Value="100nF"),
                             _item("RES-0603-10k", "Resistors", "Resistor", "R_0603_1608Metric", Value="10k")], d)
    (d / "plan.json").write_text(json.dumps(items, indent=1))
    assert {r["action"] for r in S.sync(d / "plan.json", d / "lib")["results"]} == {"added"}
    files = sorted(p.relative_to(d / "lib").as_posix() for p in (d / "lib").rglob("*"))
    for bad, says in (("{}", "not a librarian plan"), ("[]", "has no parts")):
        (d / "plan.json").write_text(bad)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = _exit_code(lambda: S.main([str(d / "plan.json"), "--to", str(d / "lib"), "--prune"]))
        assert code == 2 and says in err.getvalue() and err.getvalue().count("\n") <= 2, (bad, code, err.getvalue())
        assert sorted(p.relative_to(d / "lib").as_posix() for p in (d / "lib").rglob("*")) == files, bad


# T006: kicad-dblib refuses a {} plan and a [] plan that would empty its database
@lite
def test_kicad_dblib_refuses_a_damaged_plan(tmp_path):
    from ecadlib import kicad_dblib as KD
    (tmp_path / "out").mkdir()
    (tmp_path / "out/ecadlib.sqlite").write_bytes(b"db")
    for bad, says in (("{}", "not a librarian plan"), ("[]", "has no parts")):
        (tmp_path / "plan.json").write_text(bad)
        try:
            KD.build(tmp_path / "plan.json", tmp_path / "out")
            raise AssertionError(f"{bad}: built")
        except ValueError as e:
            assert says in str(e), e
        assert (tmp_path / "out/ecadlib.sqlite").read_bytes() == b"db"


_HOUSE = {"parameters": {"names": {"Supplier Part Number 1": "LCSC PN", "Manufacturer": "Mfr"}}}


# T038: after adopting house names, dblib-sync leaves no stale value under ecadlib's old column name
@lite
def test_sync_after_adopting_house_names_has_no_stale_column(tmp_path, monkeypatch):
    from ecadlib import rules as RU
    d = tmp_path
    monkeypatch.setenv("ECADLIB_HOME", d / "home")
    _models(d)
    items = released_anyway([_item("CAP-0402-100nF", "Capacitors", "Capacitor", "C_0402_1005Metric", Value="100nF",
                                   Manufacturer="Samsung", Supplier_Part_Number_1="C1525")], d)
    (d / "plan.json").write_text(json.dumps(items, indent=1))
    S.sync(d / "plan.json", d / "lib")
    house = RU.resolve(json.loads(json.dumps(_HOUSE)), d)
    S.sync(d / "plan.json", d / "lib", rules=house)
    items[0]["parameters"][2]["value"] = "C347222"            # re-sourced
    (d / "plan.json").write_text(json.dumps(items, indent=1))
    S.sync(d / "plan.json", d / "lib", rules=house)
    row = S.read_tables(d / "lib/ecadlib.xlsx")["Capacitors"][1][0]
    assert row["LCSC PN"] == "C347222" and row["Mfr"] == "Samsung", row
    assert not row.get("Supplier Part Number 1") and not row.get("Manufacturer"), row


# T038: the A365 parameter merge drops ecadlib's old name of a field the push now sends under its house name
def test_a365_merge_drops_the_old_name_of_a_house_named_field():
    from ecadlib import rules as RU
    house = RU.resolve(json.loads(json.dumps(_HOUSE)), ".")
    existing = {"details": {"parameters": [{"name": "Supplier Part Number 1", "value": "C1525"},
                                           {"name": "LCSC PN", "value": "C1525"}, {"name": "Notes", "value": "hand"}]}}
    item = {"parameters": [{"name": "LCSC PN", "value": "C347222"}]}
    assert A3.merged_params(existing, item, house) == [{"name": "LCSC PN", "value": "C347222"},
                                                       {"name": "Notes", "value": "hand"}]
    assert {p["name"] for p in A3.merged_params(existing, item)} == {"Supplier Part Number 1", "LCSC PN", "Notes"}


# T039: an Altium package of KiCad-sourced parts keeps the CC-BY-SA credit: NOTICE.txt and a Library Credit parameter
@lite
def test_altium_pkg_keeps_the_kicad_credit(tmp_path, monkeypatch):
    import contextlib, io
    from ecadlib import altium_pkg as PK, kicad_export as KX, librarian as LB, release_check as RC
    from tests import e2e_support as E
    monkeypatch.setenv("ECADLIB_HOME", tmp_path / "home")
    monkeypatch.chdir(tmp_path)
    E.seed_cache(tmp_path / "cache")
    (tmp_path / "ecadlib.toml").write_text("[providers]\nunofficial = true\n")
    (tmp_path / "bom.csv").write_text("Designator,Qty,Value,Footprint,Manufacturer,Mfr Part #,LCSC,Description\n"
                                      "U2,1,LM358DR,SOIC-8_3.9x4.9mm_P1.27mm,Texas Instruments,LM358DR,,Dual op amp\n")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        _exit_code(lambda: LB.main(["bom.csv", "-o", "lib", "--offline", "--cache", "cache"]))
        _exit_code(lambda: RC.main(["lib/plan.json", "--allow", "LM358DR", "--user", "test", "--reason", "checked against the datasheet"]))
        PK.build(tmp_path / "lib/plan.json", tmp_path / "pkg", log=lambda *a, **k: None)
    assert KX.KICAD_NOTICE.strip() in (tmp_path / "pkg/NOTICE.txt").read_text(encoding="utf-8")
    recs = AL.read_schlib(tmp_path / "pkg/SchLib/LM358DR.SchLib")[1][0]["records"]
    credit = [r.get("TEXT") for r in recs if r.get("RECORD") == "41" and r.get("NAME") == "Library Credit"]
    assert credit and credit[0].startswith("From the KiCad libraries"), credit


# T040: altium-native compare does not pass a missing or recipe-less folder; write does not create a mistyped one
@lite
def test_altium_native_refuses_a_missing_or_empty_folder(tmp_path):
    import contextlib, io
    from ecadlib import altium_native as AN
    for args in (["compare", str(tmp_path / "typo")], ["compare", str(tmp_path)], ["write", str(tmp_path / "typo")]):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = AN.main(args)
        assert code == 2 and err.getvalue().count("\n") == 1, (args, code, err.getvalue())
    assert not (tmp_path / "typo").exists()


# T041: check-a365 accepts the -SYM / -FP item names push gives a model named like its component
def test_check_a365_accepts_the_pushed_model_names():
    from ecadlib import upstream as UP
    it = {"name": "KT-0603R", "folder": "Components/Diodes", "parameters": [], "comment": "", "description": "",
          "symbol": {"ref": "KT-0603R"}, "footprint": {"ref": "LED_0603_1608Metric"}}
    node = {"name": "KT-0603R", "details": {"parameters": [], "symbols": [{"name": "KT-0603R-SYM"}],
                                            "footprints": [{"name": "LED_0603_1608Metric"}]}}
    rows, _ = UP.check_a365([it], [node])
    assert [r for r in rows if r["status"] in ("symbol", "footprint")] == [], rows
    node["details"]["symbols"] = [{"name": "Other"}]
    assert [r["status"] for r in UP.check_a365([it], [node])[0]] == ["symbol"]


# T090: a library dblib-sync keeps because it was changed in Altium is up_to_date with a note, not "updated"
@lite
def test_sync_reports_a_kept_altium_edit_as_up_to_date(tmp_path, monkeypatch):
    from ecadlib import altium_native as AN
    d = tmp_path
    monkeypatch.setenv("ECADLIB_HOME", d / "home")
    _models(d)
    items = released_anyway([_item("RES-0603-10k", "Resistors", "Resistor", "R_0603_1608Metric", Value="10k")], d)
    (d / "plan.json").write_text(json.dumps(items, indent=1))
    S.sync(d / "plan.json", d / "lib")
    f = d / "lib/PcbLib/R_0603_1608Metric.PcbLib"
    f.write_bytes(f.read_bytes() + b"\0")                  # stands in for Altium's edit
    monkeypatch.setattr(AN, "replace_action", lambda *a, **k: "edited")
    for _ in range(2):
        r = S.sync(d / "plan.json", d / "lib")["results"][0]
        assert r["action"] == "up_to_date" and AN.EDITED_NOTE in r["detail"], r


# T091: install-menu off Windows uses the Windows folder `build --win-dir` recorded in altium_menu.json
@lite
def test_install_menu_uses_the_recorded_windows_folder(tmp_path):
    from ecadlib import altium_menu as AM
    if os.name == "nt":
        skip("runs off Windows only")
    altium = tmp_path / "Altium Designer {0A1B2C3D}"
    altium.mkdir()
    (altium / "DXP.RCS").write_bytes(b"PL Mine Command='Client:RunCommandLine' Params='X' Caption='Mine' End\r\n")
    (tmp_path / "menu").mkdir()
    try:
        AM.install_menu_bar(tmp_path / "menu", [altium], running=lambda: False, settle_s=0)
        raise AssertionError("installed without a Windows folder")
    except ValueError as e:
        assert "build --out" in str(e) and "--win-dir 'menu" not in str(e), e
    (tmp_path / "menu/altium_menu.json").write_text(json.dumps({"win_dir": "D:\\ecadlib-menu"}))
    AM.install_menu_bar(tmp_path / "menu", [altium], running=lambda: False, settle_s=0)
    rcs = (altium / "DXP.RCS").read_text(encoding="latin-1")
    assert "ProjectName=D:\\ecadlib-menu\\ecadlib_menu.PrjScr" in rcs and "PL Mine Command=" in rcs


# T092: altium-pkg --no-native-build leaves the .ecadbuild recipes out of the package
@lite
def test_no_native_build_package_has_no_recipes(tmp_path, monkeypatch):
    from ecadlib import altium_native as AN, altium_pkg as PK
    d = tmp_path
    monkeypatch.setenv("ECADLIB_HOME", d / "home")
    _models(d)
    for f in (d / "models").rglob("*.*Lib"):              # recipes beside the models, as altium-lib writes them
        f.with_name(f.name + AN.EXT).write_text("KIND\tx\n", encoding="utf-8")
    items = released_anyway([_item("RES-0603-10k", "Resistors", "Resistor", "R_0603_1608Metric", Value="10k")], d)
    (d / "plan.json").write_text(json.dumps(items, indent=1))
    PK.build(d / "plan.json", d / "pkg", native=True)
    assert list((d / "pkg").rglob(f"*{AN.EXT}"))
    rep = PK.build(d / "plan.json", d / "pkg", native=False)
    assert not rep["native_build"] and list((d / "pkg").rglob("*.PcbLib"))
    assert list((d / "pkg").rglob(f"*{AN.EXT}")) == []
    assert list((d / "models").rglob(f"*{AN.EXT}"))        # the library's own recipes stay


# T093: an input named like a bus pin (TPS62133 SS/TR, soft start) goes left with the inputs; a real bus stays together
def test_input_named_like_a_bus_pin_goes_left():
    from ecadlib import symbol_layout as SL
    pins = [{"num": "1", "name": "SW", "type": "output"}, {"num": "9", "name": "SS/TR", "type": "input"},
            {"num": "13", "name": "EN", "type": "input"}, {"num": "5", "name": "FB", "type": "input"},
            {"num": "16", "name": "GND", "type": "power_in"}, {"num": "11", "name": "VIN", "type": "power_in"}]
    side = {p["name"]: p["side"] for p in SL.arrange_pins(pins)}
    assert side["SS/TR"] == "left" and side["EN"] == "left" and side["SW"] == "right", side
    uart = [{"num": "1", "name": "TXD", "type": "output"}, {"num": "2", "name": "RXD", "type": "input"},
            {"num": "3", "name": "VCC", "type": "power_in"}, {"num": "4", "name": "GND", "type": "power_in"}]
    side = {p["name"]: p["side"] for p in SL.arrange_pins(uart)}
    assert side["RXD"] == side["TXD"] == "right", side


# T094: altium-lib dump names the file that is not an Altium library
@lite
def test_dump_names_the_file_that_is_not_an_altium_library(tmp_path):
    import contextlib, io
    _models(tmp_path)
    good = str(tmp_path / "models/PcbLib/R_0603_1608Metric.PcbLib")
    (tmp_path / "notes.PcbLib").write_text("not an Altium library\n")
    err = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        code = _exit_code(lambda: AL.main(["dump", good, str(tmp_path / "notes.PcbLib"), good]))
    assert code == 2 and "notes.PcbLib" in err.getvalue() and "OLE2" in err.getvalue(), (code, err.getvalue())


# T095: `python3 -m ecadlib.altium_lib dump ... | head -1` stops quietly, as the `ecadlib altium-lib` form does
@lite
def test_module_form_dump_into_a_closed_pipe_has_no_traceback(tmp_path):
    _models(tmp_path)
    files = [os.path.join("models", "PcbLib", "R_0603_1608Metric.PcbLib")] * 600   # more output than a pipe buffer holds
    #                                                   (relative: Windows caps a command line at 32767 characters)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT), os.environ["PYTHONPATH"]]))
    p = subprocess.Popen([sys.executable, "-m", "ecadlib.altium_lib", "dump", *files], cwd=str(tmp_path), env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    first = p.stdout.readline()
    p.stdout.close()                                     # what `| head -1` does
    err = p.stderr.read().decode("utf-8", "replace")
    p.wait(timeout=120)
    assert first.startswith(files[0].encode()) and "Traceback" not in err and "BrokenPipe" not in err, err[-600:]


# T129: altium365 push --dry-run names a damaged local plan.json / ecadlib.toml, never "Nexar request failed"
@lite
def test_push_dry_run_names_a_damaged_local_file(tmp_path, monkeypatch):
    import contextlib, io
    from ecadlib.rules import RulesError
    monkeypatch.setenv("ECADLIB_HOME", tmp_path / "home")
    monkeypatch.chdir(tmp_path)
    plan = tmp_path / "lib/plan.json"
    plan.parent.mkdir()
    args = ["push", str(plan), "--workspace", "https://acme.365.altium.com", "--dry-run", "-o", str(tmp_path / "p.json")]
    for bad, says in (('{"a": ', "not valid JSON"), ("{}", "not a librarian plan")):
        plan.write_text(bad)
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = _exit_code(lambda: A3.main(args))
        assert code == 2 and says in err.getvalue() and "Nexar" not in err.getvalue(), (code, err.getvalue())
    plan.write_text("[]")
    (tmp_path / "lib/ecadlib.toml").write_text("[naming\n")
    try:
        A3.main(args)
        raise AssertionError("pushed with a broken ecadlib.toml")
    except RulesError as e:                               # the cli prints it as one line, exit 2
        assert "not valid TOML" in str(e), e


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_") and callable(f):
            f()
            print("ok", n)


# T095 on Windows: a write to a closed pipe raises EINVAL and the flush of an empty buffer still succeeds, so
# _pipe_gone writes a byte to find out
def test_pipe_gone_counts_windows_einval_only_when_stdout_is_gone():
    import errno, io, sys as _sys
    from ecadlib import cli
    class Gone(io.StringIO):
        def write(self, s):
            raise OSError(errno.EINVAL, "Invalid argument")
    old = _sys.stdout
    try:
        _sys.stdout = Gone()
        assert cli._pipe_gone(OSError(errno.EINVAL, "Invalid argument"))
        _sys.stdout = io.StringIO()
        assert not cli._pipe_gone(OSError(errno.EINVAL, "Invalid argument"))
        assert not cli._pipe_gone(OSError(errno.ENOENT, "No such file"))
    finally:
        _sys.stdout = old
