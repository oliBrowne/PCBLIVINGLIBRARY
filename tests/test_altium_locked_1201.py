"""Library files open in Altium (or Excel) on Windows while ecadlib writes the DbLib folder (2026-12-01).

On Windows a file another program holds open can't be renamed over: os.replace raises PermissionError. The lock is
simulated here by making fsutil.replace refuse the target, as Windows does after its retries.
    python3 -m tests.run_all test_altium_locked_1201"""
import json
from pathlib import Path

from ecadlib import altium_dblib_sync as S, fsutil
from tests.fixtures_lite import lite
from tests.test_dblib_sync import _actions, _base_items, _models, _plan


def _lock(monkeypatch, *suffixes):
    """fsutil.replace refuses a target ending in one of `suffixes` (the file is open in another program)."""
    real = fsutil.replace

    def replace(src, dst):
        if str(dst).endswith(suffixes):
            raise PermissionError(13, "The process cannot access the file because it is being used by another process",
                                  str(src), None, str(dst))
        return real(src, dst)
    monkeypatch.setattr(fsutil, "replace", replace)
    return real


def _tmp_left(d):
    return [p.name for p in Path(d).rglob("*") if p.name.endswith(".tmp")]


@lite
def test_table_open_in_altium_is_said_and_the_state_keeps_to_what_was_written(tmp_path, monkeypatch):
    """The .xlsx was replaced with a bare os.replace: with Altium's DbLib connection (or Excel) holding it, the whole
    sync raised after the model files were replaced and before ecadlib_sync.json was written."""
    _models(tmp_path)
    plan = _plan(tmp_path, _base_items())
    lib = tmp_path / "lib"
    real = _lock(monkeypatch, ".xlsx")
    out = S.sync(plan, lib)                                  # no exception
    acts = _actions(out)
    assert acts["RES-0603-10k"] == acts["CAP-0402-100nF"] == "error", out
    why = next(r["detail"] for r in out["results"] if r["name"] == "RES-0603-10k")
    assert "open in Altium or Excel" in why and "sync again" in why, why
    assert out["locked"] == ["ecadlib.xlsx"] and "open in Altium or Excel" in out["warning"], out
    # no table, so no .csv / DbLib naming rows that are not there; the model files written are recorded
    for f in ("ecadlib.xlsx", "ecadlib.csv", "ecadlib.DbLib"):
        assert not (lib / f).exists(), f
    st = json.loads((lib / S.STATE).read_text())
    assert st["rows"] == [] and "SchLib/Resistor.SchLib" in st["files"], st
    assert not _tmp_left(lib), _tmp_left(lib)
    # closed in Altium: the next sync writes the rows
    monkeypatch.setattr(fsutil, "replace", real)
    out = S.sync(plan, lib)
    assert _actions(out)["RES-0603-10k"] == "added" and (lib / "ecadlib.DbLib").exists(), out
    assert "RES-0603-10k" in json.loads((lib / S.STATE).read_text())["rows"]


@lite
def test_prune_with_the_table_open_keeps_the_row_ecadlibs(tmp_path, monkeypatch):
    """A --prune whose table write fails must not forget the rows it did not remove: the state would then call them
    hand-made and a later --prune would never remove them."""
    _models(tmp_path)
    lib = tmp_path / "lib"
    S.sync(_plan(tmp_path, _base_items()), lib)
    plan = _plan(tmp_path, [i for i in _base_items() if i["name"] != "CAP-0402-100nF"])
    real = _lock(monkeypatch, ".xlsx")
    out = S.sync(plan, lib, prune=True)
    assert _actions(out)["CAP-0402-100nF"] == "error", out
    assert "CAP-0402-100nF" in json.loads((lib / S.STATE).read_text())["rows"]
    assert "CAP-0402-100nF" in (lib / "ecadlib.csv").read_text()            # the old table, whole
    monkeypatch.setattr(fsutil, "replace", real)
    out = S.sync(plan, lib, prune=True)
    assert _actions(out)["CAP-0402-100nF"] == "removed", out
    assert "CAP-0402-100nF" not in (lib / "ecadlib.csv").read_text()


@lite
def test_dblib_and_csv_open_are_a_warning_not_a_crash(tmp_path, monkeypatch):
    """The .DbLib and .csv were rewritten in place (a crash mid-write left half a file) and a locked one raised."""
    _models(tmp_path)
    lib = tmp_path / "lib"
    real = _lock(monkeypatch, ".DbLib", ".csv")
    out = S.sync(_plan(tmp_path, _base_items()), lib)
    res = next(r for r in out["results"] if r["name"] == "RES-0603-10k")      # its row is in the table, but no .DbLib lists
    assert res["action"] == "error" and "Altium does not show this part yet" in res["detail"], out     # that table: not "added"
    assert sorted(out["locked"]) == ["ecadlib.DbLib", "ecadlib.csv"], out
    assert "ecadlib.DbLib is open in Altium or Excel" in out["warning"], out
    assert (lib / "ecadlib.xlsx").exists() and not (lib / "ecadlib.DbLib").exists()
    assert "ecadlib.DbLib" not in out["written"] and not _tmp_left(lib)
    monkeypatch.setattr(fsutil, "replace", real)
    out = S.sync(_plan(tmp_path, _base_items()), lib)
    assert {"ecadlib.DbLib", "ecadlib.csv"} <= set(out["written"]) and "locked" not in out, out
    assert _actions(out)["RES-0603-10k"] == "up_to_date", out


@lite
def test_mcp_export_dblib_lists_the_part_whose_model_is_open_in_altium(tmp_path, monkeypatch):
    """export_altium_dblib answered held / written counts only: a part skipped because its .PcbLib was open in Altium
    vanished from the reply, so an assistant could not tell the person to close it."""
    from ecadlib import mcp_server as M
    from tests.test_bughunt_ux import _demo
    ws, _ = _demo(tmp_path / "ws")
    _lock(monkeypatch, ".PcbLib")
    r = ws.export_dblib("uploads/demo/demo_bom.csv")
    assert r["failed"] and all("open in Altium" in f["reason"] for f in r["failed"]), r
    assert all(f["name"] and f["name"] not in r["held"] for f in r["failed"]), r
    tool = next(t for t in M.TOOLS if t["name"] == "export_altium_dblib")
    assert "`failed`" in tool["description"], tool


@lite
def test_altium_pkg_copy_is_atomic(tmp_path, monkeypatch):
    """altium-pkg copied each library over the old one in place (shutil.copyfile): a .SchLib open in Altium was cut
    off half written. It now goes through a temp file: a refused replace leaves the old file whole."""
    from ecadlib import altium_pkg as P
    (tmp_path / "src").mkdir()
    (tmp_path / "out").mkdir()
    (tmp_path / "src" / "A.SchLib").write_bytes(b"new")
    (tmp_path / "out" / "A.SchLib").write_bytes(b"old")
    _lock(monkeypatch, ".SchLib")
    try:
        P.collect(tmp_path / "src", tmp_path / "out")
    except PermissionError:
        pass
    else:
        raise AssertionError("a locked library must not be reported as copied")
    assert (tmp_path / "out" / "A.SchLib").read_bytes() == b"old" and not _tmp_left(tmp_path / "out")


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_altium_locked_1201."]))
