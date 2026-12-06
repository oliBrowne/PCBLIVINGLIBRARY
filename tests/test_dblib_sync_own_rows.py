"""dblib-sync only changes and prunes rows it wrote. A row someone typed into the table by hand (same Part Number as
a part the plan gains later) stays theirs: not rewritten, not moved, not marked as ecadlib's, never pruned."""
import json, tempfile
from pathlib import Path

from ecadlib import altium_dblib_sync as S
from tests.test_dblib_sync import _actions, _item, _models, _plan

CAP = lambda: _item("CAP-0402-100nF", "Capacitors", "Capacitor", "C_0402_1005Metric", Value="100nF")
RES = lambda: _item("RES-0603-10k", "Resistors", "Resistor", "R_0603_1608Metric", Value="10k", Manufacturer="Yageo")
HAND = {"Part Number": "RES-0603-10k", "Library Ref": "MyResistor", "Library Path": "MyLibs\\Mine.SchLib",
        "Footprint Ref": "MY_0603", "Footprint Path": "MyLibs\\Mine.PcbLib", "Description": "my own resistor",
        "Value": "10k", "Comment": "hand"}


def _hand_row(lib, part_number="RES-0603-10k"):
    tabs = S.read_tables(lib / "ecadlib.xlsx", keep=True)
    hdr, rows = tabs["Capacitors"]
    rows.append({**{c: "" for c in hdr}, **HAND, "Part Number": part_number})
    S.write_xlsx(lib / "ecadlib.xlsx", tabs)


def _rows(lib):
    return {r["Part Number"]: (t, r) for t, (_, rs) in S.read_tables(lib / "ecadlib.xlsx").items() for r in rs}


def _state_rows(lib):
    return json.loads((lib / S.STATE).read_text(encoding="utf-8"))["rows"]


def test_hand_made_row_is_not_taken_over_and_not_pruned():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t); _models(d)
        lib = d / "lib"
        S.sync(_plan(d, [CAP()]), lib)
        _hand_row(lib)
        out = S.sync(_plan(d, [CAP(), RES()]), lib)             # the plan gains a part of the same name
        res = next(r for r in out["results"] if r["name"] == "RES-0603-10k")
        assert res["action"] == "error" and "did not write" in res["detail"] and "--take-over-rows" in res["detail"], res
        table, row = _rows(lib)["RES-0603-10k"]
        assert table == "Capacitors" and {k: row[k] for k in HAND} == HAND      # as typed, where it was typed
        assert _state_rows(lib) == ["CAP-0402-100nF"]                           # not marked as ecadlib's
        assert not (lib / "SchLib/Resistor.SchLib").exists()                    # and no model file copied for it
        out = S.sync(_plan(d, [CAP()]), lib, prune=True)                        # the plan drops it again, with --prune
        res = next(r for r in out["results"] if r["name"] == "RES-0603-10k")
        assert res["action"] == "not_in_plan" and "not written by ecadlib" in res["detail"], res
        assert {k: _rows(lib)["RES-0603-10k"][1][k] for k in HAND} == HAND


def test_hand_made_row_differing_only_in_case_is_not_taken_over():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t); _models(d)
        lib = d / "lib"
        S.sync(_plan(d, [CAP()]), lib)
        _hand_row(lib, "res-0603-10K")                          # Altium Part Numbers ignore case
        out = S.sync(_plan(d, [CAP(), RES()]), lib)
        assert _actions(out)["RES-0603-10k"] == "error"
        assert _rows(lib)["res-0603-10K"][1]["Library Ref"] == "MyResistor"
        S.sync(_plan(d, [CAP()]), lib, prune=True)
        assert "res-0603-10K" in _rows(lib)


def test_take_over_rows_is_the_explicit_way_to_make_it_ecadlibs():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t); _models(d)
        lib = d / "lib"
        S.sync(_plan(d, [CAP()]), lib)
        _hand_row(lib)
        out = S.sync(_plan(d, [CAP(), RES()]), lib, take_over_rows=True)
        assert _actions(out)["RES-0603-10k"] == "updated"
        table, row = _rows(lib)["RES-0603-10k"]
        assert table == "Resistors" and row["Library Ref"] == "Resistor"
        assert "RES-0603-10k" in _state_rows(lib)


def test_own_rows_of_a_library_whose_state_file_was_lost_are_still_ecadlibs():
    """ecadlib_sync.json deleted (or a library copied without it): the plan's ledger still records that this plan
    published the row here, so the row is updated as before and --prune still removes it."""
    with tempfile.TemporaryDirectory() as t:
        d = Path(t); _models(d)
        lib = d / "lib"
        S.sync(_plan(d, [CAP(), RES()]), lib)
        (lib / S.STATE).unlink()
        items = [CAP(), RES()]
        items[1]["description"] = "a new description"
        out = S.sync(_plan(d, items), lib)
        assert _actions(out) == {"CAP-0402-100nF": "up_to_date", "RES-0603-10k": "updated"}, out["results"]
        assert _rows(lib)["RES-0603-10k"][1]["Description"] == "a new description"
        assert sorted(_state_rows(lib)) == ["CAP-0402-100nF", "RES-0603-10k"]
        out = S.sync(_plan(d, [CAP()]), lib, prune=True)
        assert _actions(out)["RES-0603-10k"] == "removed" and "RES-0603-10k" not in _rows(lib)


def test_forget_missing_plans_still_lets_this_plan_change_the_rows_of_the_plan_that_is_gone():
    """--forget-missing-plans drops a gone plan folder's claim "so this plan may change them": the rows ecadlib wrote
    for that plan are not hand-made rows, and the plan that takes over is not told to --take-over-rows."""
    import shutil
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        p, q, lib = d / "p", d / "q", d / "lib"
        p.mkdir(); q.mkdir(); _models(p); _models(q)
        S.sync(_plan(p, [CAP(), RES()]), lib)
        shutil.rmtree(p)
        items = [CAP(), RES()]
        items[1]["description"] = "a new description"
        out = S.sync(_plan(q, items), lib, forget_missing=True)
        acts = _actions(out)
        # (the model files are this plan folder's own builds: a file may be "updated" too)
        assert acts["CAP-0402-100nF"] in ("up_to_date", "updated") and acts["RES-0603-10k"] == "updated", out["results"]
        assert _rows(lib)["RES-0603-10k"][1]["Description"] == "a new description"
        assert sorted(_state_rows(lib)) == ["CAP-0402-100nF", "RES-0603-10k"]
