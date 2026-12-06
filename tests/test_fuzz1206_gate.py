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
    for old_sym, new_sym, old_fp, new_fp in (("A/B", "A_B", "FP1", "FP2"), ("S1", "S2", "FP/A", "FP_A"),
                                             ("SYM", "sym", "FP1", "FP2"), ("S1", "S2", "FP_A", "fp_a")):   # Windows
        d = tmp_path / f"{AL.file_stem(new_sym)}-{AL.file_stem(new_fp)}"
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
