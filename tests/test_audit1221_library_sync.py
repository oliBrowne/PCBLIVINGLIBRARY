"""Code audit 2026-12-21, group library-sync: the library a person already has never loses their work, never gets
stuck, and never quietly keeps a part that is held now (Altium DbLib, altium-pkg, KiCad export / install / package,
change control). Offline, no pytest needed: python3 -m tests.run_all test_audit1221_library_sync"""
import contextlib, io, json
from pathlib import Path

from ecadlib import altium_dblib_sync as S
from tests.fixtures_lite import lite
from tests.test_dblib_sync import _actions, _item, _models, _plan

CAP = lambda **k: _item("CAP-0402-100nF", "Capacitors", "Capacitor", "C_0402_1005Metric", Value="100nF", **k)
RES = lambda **k: _item("RES-0603-10k", "Resistors", "Resistor", "R_0603_1608Metric", Value="10k", **k)
WHY = "the datasheet says this part is 0805, not 0603"


def _held(item, why=WHY):
    return dict(item, status="held", hold_reasons=[why])


def _rows(lib, name="ecadlib"):
    return {r["Part Number"]: (t, r) for t, (_, rs) in S.read_tables(lib / f"{name}.xlsx").items() for r in rs}


def _cli(main, *argv):
    """A command's exit code and everything it printed."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = main([str(a) for a in argv])
        except SystemExit as e:
            code = e.code
    return code, out.getvalue()


# ---------------------------------------------------------------- X2: delivered before, held now
@lite
def test_x2_a_part_held_after_it_was_delivered_is_named_with_why_and_the_way_out(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    never = _held(_item("X1", "Crystals", None, "C_0402_1005Metric"), "files: no symbol model (.SchLib)")
    out = S.sync(_plan(d, [CAP(), RES(), never]), lib)
    assert "held_in_library" not in out and "warning" not in out, out     # X1 never was in the library: nothing to say
    plan = _plan(d, [CAP(), _held(RES()), never])
    out = S.sync(plan, lib)
    assert out["held_in_library"] == [{"name": "RES-0603-10k", "table": "Resistors", "why": [WHY]}], out
    for part in ("RES-0603-10k", WHY, "ecadlib.DbLib", "ecadlib review", "delete its row in ecadlib.xlsx"):
        assert part in out["warning"], (part, out["warning"])             # what the web UI and MCP show
    assert _rows(lib)["RES-0603-10k"][1]["Library Ref"] == "Resistor"     # the owner's decision: nothing taken out
    assert (lib / "SchLib/Resistor.SchLib").is_file()
    code, text = _cli(S.main, plan, "--to", lib)
    assert code in (None, 0) and f"RES-0603-10k (sheet Resistors): {WHY}." in text, text
    assert "1 held now but still in the library" in text and "delete its row in ecadlib.xlsx" in text, text
    assert S.sync(plan, lib, dry_run=True)["held_in_library"], "a dry run (MCP shows it first) says it too"
    out = S.sync(_plan(d, [CAP(), RES(), never]), lib)                     # released again: nothing left to say
    assert "held_in_library" not in out and "warning" not in out, out


@lite
def test_x2_the_way_out_it_prints_works(tmp_path):
    import openpyxl
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [CAP(), RES()]), lib)
    plan = _plan(d, [CAP(), _held(RES())])
    wb = openpyxl.load_workbook(lib / "ecadlib.xlsx")
    wb["Resistors"].delete_rows(2)
    wb.save(lib / "ecadlib.xlsx")
    out = S.sync(plan, lib, prune=True)
    assert "held_in_library" not in out and set(_rows(lib)) == {"CAP-0402-100nF"}, out
    assert "RES-0603-10k" not in (lib / "ecadlib.csv").read_text(encoding="utf-8")
    assert not (lib / "SchLib/Resistor.SchLib").exists() and (lib / "SchLib/Capacitor.SchLib").exists()


@lite
def test_x2_a_failed_recheck_and_a_part_waiting_for_sign_off_are_said_too(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [CAP(), RES()]), lib)
    items = [CAP(), dict(RES(), status="awaiting_approval")]
    out = S.sync(_plan(d, items), lib)
    assert [p["name"] for p in out["held_in_library"]] == ["RES-0603-10k"] and "waiting for sign-off" in out["warning"], out
    house = d / "house.toml"                                              # still "ready" in the plan, but the check made
    house.write_text('[parameters]\nrequired = ["Voltage"]\n')            # again (with a stricter house rule) now fails
    out = S.sync(_plan(d, [CAP(Voltage="50 V"), RES()]), lib, rules=house)
    assert next(r for r in out["results"] if r["name"] == "RES-0603-10k").get("recheck"), out
    assert [p["name"] for p in out["held_in_library"]] == ["RES-0603-10k"] and "Voltage" in out["warning"], out


@lite
def test_x2_a_row_typed_by_hand_is_not_called_ecadlibs_old_version(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [CAP()]), lib)
    tabs = S.read_tables(lib / "ecadlib.xlsx", keep=True)
    tabs["Capacitors"][1].append({"Part Number": "RES-0603-10k", "Library Ref": "Mine", "Description": "my own"})
    S.write_xlsx(lib / "ecadlib.xlsx", tabs)
    out = S.sync(_plan(d, [CAP(), _held(RES())]), lib)
    assert "held_in_library" not in out, out


@lite
def test_x2_the_altium_package_names_it(tmp_path):
    from ecadlib import altium_pkg as PKG
    d, pkg = tmp_path, tmp_path / "pkg"
    _models(d)
    PKG.build(_plan(d, [CAP(), RES()]), pkg)
    plan = _plan(d, [CAP(), _held(RES())])
    code, text = _cli(PKG.main, plan, "-o", pkg)
    assert code == 0 and f"RES-0603-10k (sheet Resistors): {WHY}." in text and "delete its row in ecadlib.xlsx" in text, text
    rep = json.loads((pkg / "altium_pkg.json").read_text(encoding="utf-8"))
    assert [p["name"] for p in rep["held_in_library"]] == ["RES-0603-10k"], rep


def _kicad(d):
    """PART1 and PART2 exported to `d`/k once; then PART2 is held -> plan.json."""
    from ecadlib import kicad_export as KX, release_check as RC
    from tests.test_release_check import make
    ok, two = make(d), make(d, name="PART2", fp_name="SOIC-8_other")
    RC.apply([ok, two], d)
    assert (ok["status"], two["status"]) == ("ready", "ready"), (ok, two)
    (d / "plan.json").write_text(json.dumps([ok, two]))
    KX.export(d / "plan.json", d / "k", "mylib", log=lambda *a, **k: None)
    (d / "plan.json").write_text(json.dumps([ok, _held(two)]))
    return d / "plan.json"


@lite
def test_x2_kicad_export_and_install_say_it_and_the_way_out_works(tmp_path):
    from ecadlib import kicad_export as KX, kicad_install as KI
    quiet = lambda *a, **k: None
    plan, k = _kicad(tmp_path), tmp_path / "k"
    env = {"KICAD_CONFIG_HOME": str(tmp_path / "cfg")}
    clean = KI.install(k, dry_run=True, environ=env, templates=[], log=quiet)
    assert not any("held" in w for w in clean["warnings"]), clean["warnings"]       # nothing is held in it yet
    rep = KX.export(plan, k, "mylib", log=quiet)
    assert KX.kept_parts(rep) == [{"name": "PART2", "why": [WHY]}], rep["skipped"]
    assert any(w.startswith("PART2: held") and "delete mylib.kicad_sym here and export again" in w for w in rep["warnings"]), rep
    said = [w for w in KI.install(k, dry_run=True, environ=env, templates=[], log=quiet)["warnings"] if "held" in w]
    assert len(said) == 1 and "PART2" in said[0] and "PART1" not in said[0] and "ecadlib review" in said[0], said
    (k / "mylib.kicad_sym").unlink()                                       # the way out it prints
    rep = KX.export(plan, k, "mylib", log=quiet)
    text = (k / "mylib.kicad_sym").read_text(encoding="utf-8")
    assert '"PART1"' in text and '"PART2"' not in text and KX.kept_parts(rep) == [], rep["kept"]
    assert not (k / "mylib.pretty/SOIC-8_other.kicad_mod").exists()
    assert not any("held" in w for w in KI.install(k, dry_run=True, environ=env, templates=[], log=quiet)["warnings"])


@lite
def test_x2_the_kicad_package_names_it(tmp_path):
    from ecadlib import kicad_pcm as PCM
    plan, lines, z = _kicad(tmp_path), [], tmp_path / "z"
    first = json.loads(plan.read_text())
    (tmp_path / "plan.json").write_text(json.dumps([dict(i, status="ready", hold_reasons=[]) for i in first]))
    assert PCM.build(plan, z, "mylib", log=lines.append)["held_in_library"] == []
    assert not any("PART2" in ln for ln in lines), lines
    (tmp_path / "plan.json").write_text(json.dumps(first))
    rep = PCM.build(plan, z, "mylib", log=lines.append)
    assert rep["held_in_library"] == [{"name": "PART2", "why": [WHY]}], rep
    assert any("PART2" in ln and WHY in ln and "to take it out, delete" in ln for ln in lines), lines


@lite
def test_x2_the_app_shows_it(tmp_path):
    from ecadlib import app as APP
    (tmp_path / "ws").mkdir()
    ws = APP.Workspace(tmp_path / "ws")
    (ws.root / "bom.csv").write_text("RefDes,MPN\nR1,RES-0603-10k\n", encoding="utf-8")
    d = ws._librarian_dir(ws.root / "bom.csv")
    d.mkdir(parents=True, exist_ok=True)
    _models(d)
    _plan(d, [CAP(), RES()])
    assert ws.export_dblib("bom.csv")["held_in_library"] == []
    _plan(d, [CAP(), _held(RES())])
    r = ws.export_dblib("bom.csv")
    assert [p["name"] for p in r["held_in_library"]] == ["RES-0603-10k"] and WHY in r["warning"], r
