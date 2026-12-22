"""Extreme test 2026-12-22: Windows and Mac file rules. Most pass on Linux; they are meant for the Windows and macOS
CI jobs (names Windows reserves, names that differ only in case, CRLF files, a file another program holds, long paths)."""
import contextlib, csv, io, json, os, sys, threading, unittest

from tests.fixtures_lite import lite


def _run(tmp_path, rows, eol="\r\n", folder="lib"):
    from ecadlib import librarian as L
    bom = tmp_path / "bom.csv"
    with open(bom, "w", newline="", encoding="utf-8") as f:
        csv.writer(f, lineterminator=eol).writerows(rows)
    out = tmp_path / folder
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            L.main([str(bom), "-o", str(out), "--offline", "--sources", "standard", "--cache", str(tmp_path / "cache")])
        except SystemExit:
            pass
    return out, json.loads((out / "plan.json").read_text(encoding="utf-8"))


HEAD = ["Designator", "Value", "Footprint", "Manufacturer", "MPN", "Description"]


@lite
def test_part_numbers_windows_reserves_give_files_windows_can_open(tmp_path):
    """MPNs NUL, aux, COM1.x, 'LPT1 ' and ones ending in a dot: each part's files exist under a name Windows takes."""
    from ecadlib import fsutil as FS
    names = ["NUL", "aux", "COM1.x", "CON", "PART."]
    out, plan = _run(tmp_path, [HEAD] + [[f"D{i}", n, "SMA", "ACME", n, "DIODE SCHOTTKY"] for i, n in enumerate(names, 1)])
    assert len(plan) == len(names)
    files = [f for f in (out / "models").rglob("*") if f.is_file()]
    assert files
    for f in files:
        assert f.name.split(".")[0].rstrip(" ").upper() not in FS.DEVICE_NAMES and not f.stem.endswith((".", " ")), f
        assert f.stat().st_size > 0
    for q in plan:
        for k in ("symbol", "footprint"):
            if (q.get(k) or {}).get("file"):
                assert (out / q[k]["file"]).is_file(), (q["name"], k)


@lite
def test_parts_that_differ_only_in_case_never_share_a_symbol_file(tmp_path):
    """On Windows and macOS 'Abc1.SchLib' and 'ABC1.SchLib' are one file: two different parts must not land in it."""
    out, plan = _run(tmp_path, [HEAD, ["D1", "Abc1", "SMA", "ACME", "Abc1", "DIODE SCHOTTKY"],
                                ["Q1", "ABC1", "SOT-23", "OTHER", "ABC1", "NPN TRANSISTOR"]])
    refs = [str(q["symbol"].get("file") or "").lower() for q in plan if q["symbol"].get("file")]
    assert len(refs) == len(set(refs)) or len(plan) == 1 or all(q["status"] != "ready" for q in plan), refs


@lite
def test_crlf_and_lf_files_read_the_same(tmp_path):
    rows = [HEAD, ["R1", "10k", "0603", "", "", "chip resistor"], ["R2", "47k", "0402", "", "", "two\nlines"]]
    pick = lambda plan: [(q["name"], q["status"], q["parameters"]) for q in plan]
    out, a = _run(tmp_path, rows, "\r\n", "a")
    _, b = _run(tmp_path, rows, "\n", "b")
    assert pick(a) == pick(b) and any(q["status"] == "ready" for q in a)
    for f in ("plan.json", "librarian_state.json"):                 # git's autocrlf / an editor rewrote them
        p = out / f
        p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert pick(_run(tmp_path, rows, "\r\n", "a")[1]) == pick(a)


@lite
def test_a_file_held_open_for_a_moment_is_still_replaced(tmp_path):
    """A virus scanner or Excel holds the target for 0.3 s: on Windows the rename is refused until it lets go."""
    from ecadlib import fsutil as FS
    f = tmp_path / "plan.json"
    f.write_text("old", encoding="utf-8")
    h = open(f, "rb")
    t = threading.Timer(0.3, h.close)
    t.start()
    try:
        FS.write_text_atomic(f, "new")
    finally:
        t.join()
    assert f.read_text(encoding="utf-8") == "new" and [x.name for x in tmp_path.iterdir()] == ["plan.json"]


@lite
def test_a_file_that_stays_open_leaves_the_old_one_whole(tmp_path):
    """Excel keeps the target open: the write fails with an error, the old file is whole, no temp file stays."""
    if sys.platform != "win32":                                     # elsewhere the rename goes through
        raise unittest.SkipTest("Windows only")
    from ecadlib import fsutil as FS
    f = tmp_path / "ecadlib.xlsx"
    f.write_bytes(b"old")
    with open(f, "rb"):
        try:
            FS.write_bytes_atomic(f, b"new")
            raise AssertionError("replaced an open file")
        except PermissionError:
            pass
    assert f.read_bytes() == b"old" and [x.name for x in tmp_path.iterdir()] == ["ecadlib.xlsx"]


@lite
def test_a_library_folder_near_the_260_character_limit_is_whole_or_refused(tmp_path):
    """A deep OneDrive folder. Windows without long-path support refuses paths of 260 characters: then an OSError with
    the path is right; a plan that names a file which is not there is not."""
    deep = "x" * max(20, 215 - len(str(tmp_path)))
    try:
        out, plan = _run(tmp_path, [HEAD, ["D1", "SS34", "SMA", "ACME", "SS34-A-RATHER-LONG-PART-NUMBER", "DIODE SCHOTTKY"],
                                    ["R1", "10k", "0603", "", "", "chip resistor"]], folder=deep)
    except (OSError, ValueError):
        assert os.name == "nt"
        return
    for q in plan:
        for k in ("symbol", "footprint"):
            if (q.get(k) or {}).get("file"):
                assert (out / q[k]["file"]).is_file(), (q["name"], q[k]["file"])
