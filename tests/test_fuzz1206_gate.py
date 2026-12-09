"""Property-based bug hunt (2026-12-06), gate area: the release check, and the KiCad / Altium DbLib / parts-table
writers behind it. Each test is a counterexample found by a hypothesis harness, made deterministic."""
import copy, json
from pathlib import Path

from ecadlib import altium_dblib_sync as DS, altium_lib as AL, kicad_import as K, release_check as RC
from tests.fixtures_lite import lite
from tests.test_release_check import PARAMS, SOIC


def _part(d, i, name, sym, fp, tag="A"):
    """A plan item with its own .SchLib / .PcbLib / .kicad_mod under d/models (files s<i> / f<i>): symbol `sym` whose
    pins are named <tag>1..8 on the SOIC-8 land drawn as footprint `fp`."""
    m = Path(d) / "models"
    for s in ("SchLib", "PcbLib", "KiCad"):
        (m / s).mkdir(parents=True, exist_ok=True)
    pins = [{"num": str(p), "name": f"{tag}{p}", "type": "io", "side": "left"} for p in range(1, 9)]
    AL.write_schlib(m / "SchLib" / f"s{i}.SchLib", [AL.ic_symbol(sym, pins, footprint=fp)])
    kmod = SOIC.replace("SOIC-8_3.9x4.9mm_P1.27mm", fp)
    land, t = K.convert_footprint(kmod, fp)
    K.add_body(land, t, None, 1.75)
    AL.write_pcblib(m / "PcbLib" / f"f{i}.PcbLib", [land])
    (m / "KiCad" / f"f{i}.kicad_mod").write_text(kmod, encoding="utf-8")
    return {"name": name, "folder": "Components/ICs", "description": "Test part", "comment": name,
            "parameters": [dict(p) for p in PARAMS], "cleared": [], "status": "ready",
            "symbol": {"ref": sym, "file": f"models/SchLib/s{i}.SchLib"},
            "footprint": {"ref": fp, "file": f"models/PcbLib/f{i}.PcbLib", "kicad_mod": f"models/KiCad/f{i}.kicad_mod"},
            "source": {"symbol": "local:x", "footprint": "local:ecadlib:SOIC-8"}}


def _plan(d, items):
    RC.apply(items, d)
    assert [i["status"] for i in items] == ["ready"] * len(items), [(i["name"], i["hold_reasons"]) for i in items]
    p = Path(d) / "plan.json"
    p.write_text(json.dumps(items, indent=2), encoding="utf-8")
    return p


def _rows(lib):
    return {r["Part Number"]: r for _, rows in DS.read_tables(Path(lib) / "ecadlib.xlsx").values() for r in rows}


def _acts(out):
    return {r["name"]: r["action"] for r in out["results"] if r.get("kind") is None}


def _row_models_read_back(lib):
    """Every DbLib row's Library / Footprint Path holds the entry its Ref names (what Altium looks up to place it)."""
    bad = []
    for pn, r in _rows(lib).items():
        for d, w in (("SchLib", "Library"), ("PcbLib", "Footprint")):
            err = DS._readback(Path(lib) / r[f"{w} Path"].replace("\\", "/"), d, r[f"{w} Ref"])
            if err:
                bad.append(f"{pn}: {err}")
    return bad


@lite
def test_dblib_a_new_part_never_takes_the_model_file_of_a_released_part(tmp_path):
    """Two model names that give one file name ('A/B' and 'A_B' are both SchLib/A_B.SchLib; 'FP/A' and 'FP_A' both
    PcbLib/FP_A.PcbLib) were only told apart within one run, first come first served. A part released into the DbLib
    earlier lost when a new part came before it in the plan: the new part's file replaced the released one's
    ("SchLib/A_B.SchLib updated"), and the released row stayed in the table naming a symbol / footprint its file no
    longer held. The released part keeps its file; the new one is refused with the reason."""
    for k, (old_sym, new_sym, old_fp, new_fp) in enumerate((("A/B", "A_B", "FP1", "FP2"), ("S1", "S2", "FP/A", "FP_A"),
                                                            ("SYM", "sym", "FP1", "FP2"), ("S1", "S2", "FP_A", "fp_a"))):
        d = tmp_path / f"case{k}"                             # (not named after the models: two differ only in case)
        d.mkdir()
        lib = d / "dblib"
        one = _part(d, 0, "P_ONE", old_sym, old_fp, "A")
        assert _acts(DS.sync(_plan(d, [one]), lib)) == {"P_ONE": "added"}
        assert _row_models_read_back(lib) == []
        new = _part(d, 1, "A_FIRST", new_sym, new_fp, "B")
        out = DS.sync(_plan(d, [new, one]), lib)              # the new part comes first in the plan
        assert _row_models_read_back(lib) == [], (_row_models_read_back(lib), out["results"])
        acts = _acts(out)
        assert acts["P_ONE"] == "up_to_date" and acts["A_FIRST"] == "error", out["results"]
        why = next(r["detail"] for r in out["results"] if r["name"] == "A_FIRST")
        assert "P_ONE" in why and "rename" in why, why
        assert set(_rows(lib)) == {"P_ONE"}, set(_rows(lib))
        again = DS.sync(d / "plan.json", lib)                  # and the same on the next run
        assert _acts(again) == acts and _row_models_read_back(lib) == [], again["results"]


@lite
def test_dblib_a_shared_model_renamed_in_the_plan_still_syncs(tmp_path):
    """The other side of the rule above: two parts that share a symbol whose name changes ('A/B' -> 'A_B', one file
    name) are both updated in one run; neither is refused for the other's row, which this run rewrites too."""
    lib = tmp_path / "dblib"
    one, two = _part(tmp_path, 0, "P_ONE", "A/B", "FP1"), _part(tmp_path, 0, "P_TWO", "A/B", "FP1")
    assert _acts(DS.sync(_plan(tmp_path, [one, two]), lib)) == {"P_ONE": "added", "P_TWO": "added"}
    one, two = _part(tmp_path, 0, "P_ONE", "A_B", "FP1"), _part(tmp_path, 0, "P_TWO", "A_B", "FP1")
    out = DS.sync(_plan(tmp_path, [one, two]), lib)
    assert _acts(out) == {"P_ONE": "updated", "P_TWO": "updated"}, out["results"]
    assert _row_models_read_back(lib) == [] and {r["Library Ref"] for r in _rows(lib).values()} == {"A_B"}


@lite
def test_release_check_holds_a_broken_plan_entry_instead_of_stopping(tmp_path):
    """One entry of plan.json the check could not get through (a footprint name Altium cannot store, a footprint with
    a file and no name, a null where a list belongs, a number as the symbol's file: a hand edit, or a writer's slip)
    ended `ecadlib release-check` with a traceback, so no part of the plan was checked and nothing said which entry
    was at fault. The entry is held with the reason, as a file that does not read back is; the rest is checked."""
    def broken(i):
        it = _part(tmp_path, i, f"BAD{i}", f"S{i}", f"FP{i}")
        if i == 1:
            it["footprint"]["ref"] = "FP1 封装"                    # no cp1252 form: altium_lib.lib_name refuses it
        elif i == 2:
            del it["footprint"]["ref"], it["footprint"]["kicad_mod"]
        elif i == 3:
            it["librarian"] = {"notes": None, "review": None}
        elif i == 4:
            it["symbol"]["file"] = 7
        return it
    items = [_part(tmp_path, 0, "GOOD", "S0", "FP0")] + [broken(i) for i in (1, 2, 3, 4)]
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(items), encoding="utf-8")
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        code = RC.main([str(plan)])
    got = {i["name"]: i for i in json.loads(plan.read_text(encoding="utf-8"))}
    assert code == 2 and got["GOOD"]["status"] == "ready", (code, got["GOOD"])
    for n in ("BAD1", "BAD2", "BAD4"):
        assert got[n]["status"] == "held" and got[n]["hold_reasons"][0].startswith("files: "), (n, got[n]["hold_reasons"])
        assert "could not be checked" in got[n]["hold_reasons"][0], got[n]["hold_reasons"]
        assert RC.publish_problems(dict(got[n], status="ready"), tmp_path, writes_files=True), n   # nor does a publisher pass it
    assert got["BAD3"]["status"] == "ready", got["BAD3"]                # a null list is an empty list
    RC.apply(items, tmp_path, allow=["BAD1"])                           # and no --allow covers an unchecked part
    assert items[1]["status"] == "held" and "cannot be overridden" in items[1]["hold_reasons"][0], items[1]


@lite
def test_a_plan_entry_whose_allow_block_is_not_an_object_is_refused_by_name(tmp_path):
    """`"allow": "yes"` typed into plan.json (also "librarian" / "release_check" as text) ended release-check and the
    publishers with AttributeError: 'str' object has no attribute 'get'. It is refused like any other broken entry:
    the message names the part and the field, and the plan is not rewritten."""
    import contextlib, io
    for field in ("allow", "librarian", "release_check"):
        it = dict(_part(tmp_path, 0, "P1", "S1", "FP1"), **{field: "yes"})
        plan = tmp_path / "plan.json"
        plan.write_text(json.dumps([it]), encoding="utf-8")
        before, err = plan.read_bytes(), io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = RC.main([str(plan)])
        assert code == 2 and f'P1: "{field}" must be an object' in err.getvalue(), (code, err.getvalue())
        assert plan.read_bytes() == before
        try:
            DS.sync(plan, tmp_path / "dblib")
            raise AssertionError("synced a broken plan")
        except ValueError as e:
            assert f'"{field}" must be an object' in str(e), e


@lite
def test_parts_table_is_replaced_whole_or_not_at_all(tmp_path):
    """export-parts wrote parts.csv / .json / .xlsx in place: a run stopped half way (Ctrl-C, a full disk, the
    computer going to sleep on a network drive) left a cut-off table. A cut-off .csv reads as a valid, shorter table
    (a PLM import takes it as the whole library), and a cut-off .json / .xlsx reads as no table at all, so the rows
    kept for released parts that are held now (previous_rows) were dropped by the next export. The old file now
    stays whole until the new one is complete."""
    from ecadlib import parts_export as PE, sheetsafe as SS
    import openpyxl
    rows = [dict(dict.fromkeys(PE.COLUMNS, ""), **{"Part ID": f"P{i}", "Status": "ready", "Other Parameters": {}})
            for i in range(5)]
    for fmt in ("csv", "json", "xlsx"):
        out = tmp_path / f"parts.{fmt}"
        PE.write(rows, out, fmt)
        before = out.read_bytes()
        assert sorted(PE.previous_rows(out)) == [f"P{i}" for i in range(5)]
        real = (SS.DictWriter.writerow, json.dumps, openpyxl.Workbook.save)
        calls = []

        def cut(*a, **k):                                 # the run dies after part of the table went out
            calls.append(1)
            if fmt == "xlsx":
                Path(a[1]).write_bytes(before[:200])
            if fmt != "csv" or len(calls) > 2:
                raise KeyboardInterrupt
            return real[0](*a, **k)
        SS.DictWriter.writerow, PE.json.dumps, openpyxl.Workbook.save = (
            cut if fmt == "csv" else real[0], cut if fmt == "json" else real[1], cut if fmt == "xlsx" else real[2])
        try:
            PE.write(rows + [dict(rows[0], **{"Part ID": "P9"})], out, fmt)
            raise AssertionError("the write was not interrupted")
        except KeyboardInterrupt:
            pass
        finally:
            SS.DictWriter.writerow, PE.json.dumps, openpyxl.Workbook.save = real
        assert out.read_bytes() == before, f"{fmt}: the table was left cut off"
        assert [p.name for p in tmp_path.iterdir() if p.name != out.name and p.name.startswith(("parts", ".parts"))
                and fmt in p.name] == [], sorted(p.name for p in tmp_path.iterdir())


@lite
def test_kicad_export_keeps_a_released_part_whose_files_fail_to_write_this_time(tmp_path):
    """A part exported before whose footprint (or symbol) raised during a later export (a full disk, a file another
    program holds: any error while its files were read or staged) lost its .kicad_mod as a "stale" file while its
    symbol stayed in the library with an empty Footprint field, or lost its symbol with the note "not in this plan".
    It is now kept as exported before, like a part the release check holds, and the error is still reported."""
    from ecadlib import kicad_export as KX, sexpr
    items = [_part(tmp_path, i, f"P{i}", f"S{i}", f"FP{i}") for i in range(3)]
    plan, out = _plan(tmp_path, items), tmp_path / "kicad"
    quiet = lambda *a, **k: None
    rep = KX.export(plan, out, "ecadlib", log=quiet)
    assert not rep["errors"] and len(rep["parts"]) == 3, rep["errors"]

    def state():
        syms = {str(s[1]): {str(p[1]): str(p[2]) for p in sexpr.find(s, "property")}
                for s in sexpr.find(sexpr.parse((out / "ecadlib.kicad_sym").read_text(encoding="utf-8")), "symbol")}
        return ({k: v["Footprint"] for k, v in syms.items()},
                {p.name: p.read_bytes() for p in (out / "ecadlib.pretty").glob("*.kicad_mod")})
    before, real = state(), Path.write_bytes
    for nth in (1, 2):                                    # the first staged file is P0's footprint source, the second
        calls = []                                        # its symbol source

        def write_bytes(self, data):
            calls.append(self)
            if len(calls) == nth:
                raise OSError(28, "No space left on device")
            return real(self, data)
        Path.write_bytes = write_bytes
        try:
            rep = KX.export(plan, out, "ecadlib", log=quiet)
        finally:
            Path.write_bytes = real
        assert len(rep["errors"]) == 1 and "P0" in rep["errors"][0] and "No space left" in rep["errors"][0], rep["errors"]
        assert state() == before, (nth, state()[0], sorted(state()[1]), rep["warnings"])
        assert [k["part"] for k in rep["kept"]] == ["P0"], rep["kept"]
    rep = KX.export(plan, out, "ecadlib", log=quiet)        # and the next good run is a plain export again
    assert not rep["errors"] and not rep["kept"] and state() == before, (rep["errors"], rep["kept"])
