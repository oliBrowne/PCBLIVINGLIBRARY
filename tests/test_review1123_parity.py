"""Full review 2026-11-23, finding 3.5: `ecadlib parity` said ok and exited 0 when it had compared nothing (the
Altium files missing, or no part with files to read). A run that compared no part is not a pass, and a file the plan
names that is not there is a difference, never "skipped"."""
import contextlib, io, json

from ecadlib import altium_lib as AL, parity as P
from tests.fixtures_lite import clean_all, scratch

PINS = [{"num": "1", "name": "A", "type": "passive", "side": "left"}, {"num": "2", "name": "K", "type": "passive", "side": "right"}]
KMOD = ('(footprint "NETTIE" (layer "F.Cu") (attr smd) (fp_line (start -2 -1) (end 2 -1) (stroke (width 0.12) (type solid)) '
        '(layer "F.SilkS")) (pad "1" smd rect (at -1 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask")) '
        '(pad "2" smd rect (at 1 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask")))')


def _run_parity(plan, out):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        code = P.main([str(plan), "-o", str(out), "--no-pyaltiumlib"])
    return code, buf.getvalue()


def _parity_lib():
    """A one-part library with a .kicad_mod beside its .PcbLib -> (folder, plan.json)."""
    d = scratch("ecadlib-r1123-")
    (d / "models" / "PcbLib").mkdir(parents=True)
    (d / "models" / "SchLib").mkdir()
    (d / "models" / "KiCad").mkdir()
    text = KMOD
    AL.write_pcblib(d / "models" / "PcbLib" / "NETTIE.PcbLib", [AL.footprint_from_kicad(text)])
    (d / "models" / "KiCad" / "NETTIE.kicad_mod").write_text(text, encoding="utf-8")
    AL.write_schlib(d / "models" / "SchLib" / "NT.SchLib", [AL.ic_symbol("NT", PINS, footprint="NETTIE", layout=False)])
    item = {"name": "NT1", "status": "ready", "parameters": [{"name": "Value", "value": "NetTie"}],
            "symbol": {"ref": "NT", "file": "models/SchLib/NT.SchLib"},
            "footprint": {"ref": "NETTIE", "file": "models/PcbLib/NETTIE.PcbLib", "kicad_mod": "models/KiCad/NETTIE.kicad_mod"}}
    plan = d / "plan.json"
    plan.write_text(json.dumps([item]), encoding="utf-8")
    return d, plan, item


def test_parity_of_a_library_that_reads_back_the_same_is_ok_and_exits_0():
    d, plan, _ = _parity_lib()
    rep = P.check_plan(plan, second_reader=False)
    assert rep["ok"] and rep["compared"] == 1 and not rep["nothing_compared"], rep["parts"]
    code, said = _run_parity(plan, d / "parity")
    assert code == 0 and "Nothing was compared" not in said, said


def test_parity_with_the_altium_files_missing_is_not_ok_and_exits_1():
    d, plan, _ = _parity_lib()
    (d / "models" / "PcbLib" / "NETTIE.PcbLib").unlink()
    (d / "models" / "SchLib" / "NT.SchLib").unlink()
    rep = P.check_plan(plan, second_reader=False)
    [p] = rep["parts"]
    assert not rep["ok"] and rep["nothing_compared"] and p["result"] == "mismatch", rep
    msgs = [x["msg"] for x in p["diffs"]]
    assert any(m.startswith("NETTIE.PcbLib is named in the plan but the file is not there") for m in msgs), msgs
    assert any(m.startswith("NT.SchLib is named in the plan but the file is not there") for m in msgs), msgs
    code, said = _run_parity(plan, d / "parity")
    assert code == 1 and "No part could be compared" in said, said


def test_parity_that_compared_nothing_says_so_and_exits_1():
    """Parts with no files to read at all (none named): every part is skipped. That is not a pass."""
    d, plan, item = _parity_lib()
    plan.write_text(json.dumps([dict(item, symbol=None, footprint=None)]), encoding="utf-8")
    rep = P.check_plan(plan, second_reader=False)
    assert rep["counts"] == {"match": 0, "mismatch": 0, "skipped": 1, "database_errors": 0}
    assert not rep["ok"] and rep["nothing_compared"] and rep["compared"] == 0
    code, said = _run_parity(plan, d / "parity")
    assert code == 1 and "Nothing was compared" in said and "This is not a pass." in said, said
    md = P.report_file(d / "parity", ".md").read_text(encoding="utf-8")
    assert "Nothing was compared" in md and "of every compared part read back the same" not in md, md
    plan.write_text("[]", encoding="utf-8")
    code, said = _run_parity(plan, d / "parity")
    assert code == 1 and "the plan has no parts" in said, said


clean_all(globals())
