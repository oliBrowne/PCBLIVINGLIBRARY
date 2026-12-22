"""Audit of 2026-12-21, group bloat: what taking code out, and looking at the names that are left, turned up."""
import io, json
from contextlib import redirect_stderr, redirect_stdout

from tests.fixtures_lite import lite


@lite
def test_project_check_of_an_altium_project_starts(tmp_path, monkeypatch):
    """`ecadlib project check BOARD.PrjPcb` ended in "internal error (ImportError: cannot import name 'usercfg')" from
    its first day: the module is called userconfig."""
    from ecadlib import project_check as PC
    seen = []
    monkeypatch.setattr(PC, "check_altium", lambda path, client, ws, library=None: seen.append((path, type(client).__name__, ws)) or {"held": []})
    monkeypatch.setenv("NEXAR_TOKEN", "")
    board, ws = str(tmp_path / "board.PrjPcb"), "https://acme.365.altium.com"

    def run(*more):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            return PC.main(["check", board, "--json", *more]), out.getvalue(), err.getvalue()
    code, _, err = run()
    assert code == 2 and "--workspace URL" in err, err
    code, _, err = run("--workspace", ws)
    assert code == 2 and "NEXAR_TOKEN" in err and not seen, err
    monkeypatch.setenv("NEXAR_TOKEN", "a-token")
    code, out, err = run("--workspace", ws)
    assert (code, json.loads(out), seen) == (0, {"held": []}, [(board, "Nexar", ws)]), err


# two parts of a plan.json as release 0.3.1 wrote it (`ecadlib librarian bom.csv --offline` with the code of tag v0.3.1),
# its longer texts left out; the second one with a status that release's Altium 365 pull gave
PLAN_031 = [
    {"name": "RES-0603-10k", "folder": "Components/Resistors", "description": "RES 10k 1% 0603", "comment": "=Value",
     "parameters": [{"name": "Value", "value": "10k"}, {"name": "Manufacturer", "value": "Yageo"},
                    {"name": "Manufacturer Part Number", "value": "RC0603FR-0710KL"},
                    {"name": "ComponentLink2URL", "value": "https://www.lcsc.com/datasheet/C98220.pdf"}],
     "cleared": ["Supplier 2", "Supplier Part Number 2"],
     "symbol": {"ref": "Resistor", "file": "models/SchLib/Resistor.SchLib"},
     "footprint": {"ref": "0603", "file": "models/PcbLib/0603.PcbLib", "kicad_mod": "models/KiCad/0603.kicad_mod"},
     "status": "ready", "source": {"symbol": "standard:R", "footprint": "standard:Resistor_SMD:R_0603_1608Metric"},
     "field_sources": {"ComponentLink2URL": "LCSC datasheet URL pattern (not fetched)"}, "verify": [],
     "librarian": {"tried": ["standard: footprint Resistor_SMD:R_0603_1608Metric"], "review": [], "notes": []},
     "hold_reasons": [], "release_check": {"result": "pass", "failures": [], "warnings": [], "parity": "match", "height": 0.5}},
    {"name": "2N7002", "folder": "Components/Transistors", "description": "MOSFET N-CH 60V SOT-23", "comment": "2N7002",
     "parameters": [{"name": "Manufacturer Part Number", "value": "2N7002"}], "cleared": [],
     "symbol": {"ref": "2N7002", "file": "models/SchLib/2N7002.SchLib"},
     "footprint": {"ref": "SOT-23", "file": "models/PcbLib/SOT-23.PcbLib"}, "status": "existing", "a365": {"guid": "x"},
     "source": {"symbol": "kicad:Transistor_FET:2N7002", "footprint": "kicad:Package_TO_SOT_SMD:SOT-23"}, "verify": []}]


@lite
def test_a_plan_a_released_version_wrote_still_loads(tmp_path):
    """The shared store was on main from 23 November to 16 December 2026 only, after 0.4.1 and before 0.4.2, so its
    leftovers went. A plan of a release is read as before, and a status only a release's cut feature wrote still holds."""
    from ecadlib import kicad_export as KX, librarian as L, release_check as RC
    f = tmp_path / "plan.json"
    f.write_text(json.dumps(PLAN_031), encoding="utf-8")
    ready, old = KX.load_plan(f)
    assert ready == PLAN_031[0] and RC.doubts(ready) == [] and RC.chip_size_problem(ready) is None, ready
    assert old["status"] == "held" and old["hold_reasons"] == ["old status: existing"] and "a365" not in old, old
    assert [L.kicad_origin(it, h) for it in (ready, old) for h in ("symbol", "footprint")] == [False, False, True, True]


@lite
def test_a_part_the_removed_store_vouched_for_waits_for_a_person(tmp_path):
    """A folder of a version between the two releases: a part built from a store record, or released because one agreed
    with it, may be a record that was withdrawn since. Nothing can say so any more, so it is held."""
    from ecadlib import librarian as L, messages as M, release_check as RC, rules as RU
    record, land = "store:0123456789abcdef0123456789abcdef@r3", "kicad:Resistor_SMD:R_0402_1005Metric"
    built = dict(PLAN_031[0], source={"symbol": "kicad:Device:R", "footprint": record}, store={"footprint": land}, verify=["another"])
    assert RC.doubts(built) == ["another", RC.STORE_GONE] == RC.doubts(dict(built, verify=["another", RC.STORE_GONE]))
    assert f"verify: {RC.STORE_GONE}" in RC.publish_problems(built, tmp_path, RU.load({}), policy={})     # even one called ready
    looked = "datasheet reader output (footprint, symbol): compare with the PDF"
    agreed = dict(PLAN_031[0], store_check={"result": "agreed", "lifted": [looked]})
    assert RC.doubts(agreed) == [looked, RC.STORE_LIFTED]
    for other in ({"result": "agreed", "lifted": [looked], "revoked": "withdrawn"}, {"result": "disagreed"}, ["junk"]):
        assert RC.doubts(dict(PLAN_031[0], store_check=other)) == []
    for text in (RC.STORE_GONE, RC.STORE_LIFTED, "shared store record ACME|R1 r1 was withdrawn from the store: build it again"):
        assert M.explain(f"verify: {text}")["code"] == "store.removed", text
    # what the record was made from still says which size the land is
    small = dict(built, parameters=[{"name": "Manufacturer Part Number", "value": "RC0603FR-0710KL"}])
    assert "0402" in RC.chip_size_problem(small) and RC.chip_size_problem(dict(small, store={})) is None
    # and a run on such a folder: the part it skips as finished is held
    bom = tmp_path / "bom.csv"
    bom.write_text("Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description\n"
                   "R1,1,10k,0603,Yageo,RC0603FR-0710KL,RES 10k 1% 0603\n", encoding="utf-8")
    run = lambda: L.run(bom, out=tmp_path / "out", offline=True, cache=tmp_path / "cache", sources=["standard"], log=lambda *a: None)[0]
    it, state_f = run(), tmp_path / "out" / "librarian_state.json"
    assert it["status"] == "ready", it.get("hold_reasons")
    state = json.loads(state_f.read_text(encoding="utf-8"))
    half = state[it["name"]]["footprint"]
    half.update(origin=half["source"], source=record)
    state_f.write_text(json.dumps(state), encoding="utf-8")
    it = run()
    assert it["status"] == "held" and it["hold_reasons"] == [f"verify: {RC.STORE_GONE}"], it.get("hold_reasons")
