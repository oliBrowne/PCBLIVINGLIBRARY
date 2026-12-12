"""Two agreeing reads by your assistant release a part, flagged (Oliver 2026-12-12: "yes they can skip i think but
flag it but pass it").

With reader = "assistant" the second read is the same assistant reading the same PDF, so it was never counted as an
independent source and every such part waited for a person (decision 2026-12-01). Now, when that second read is all
that stood between the read and an agreement, the part is released on the two agreeing reads and carries a flag
saying no person checked it. [datasheet] agreeing_reads = "hold" keeps the old rule. A second read that disagrees still
holds, and the cross-check status itself stays "self-checked".
Plain functions: python3 -m tests.run_all test_agreeing_reads_1212"""
import json
import tempfile
from pathlib import Path

from ecadlib import crosscheck as CC, datasheet as D, ds_assistant as DA, librarian as L

HOLD = {"datasheet": {"reader": "assistant", "agreeing_reads": "hold"}}


def _both_reads(d, api, rules):
    """The first read and an agreeing second read, both answered by the assistant -> the read's result."""
    from tests import test_assistant_second_read_1123 as AS, test_crosscheck as TC, test_ds_assistant as TA
    try:
        TA._read(d, api, rules)
    except D.AssistantPending:
        pass
    (f,) = [p for p in DA.root(Path(d) / "out").iterdir() if p.is_dir()]
    (f / "answer.json").write_text(json.dumps(TC.first()), encoding="utf-8")
    try:
        TA._read(d, api, rules)
    except D.AssistantPending:
        pass
    (c,) = AS._check_folders(d)
    (c / "answer.json").write_text(json.dumps(TC.check_answer()), encoding="utf-8")
    return TA._read(d, api, rules)[1]


def test_two_agreeing_assistant_reads_release_the_part_flagged():
    from tests import test_ds_assistant as TA
    api = TA._api()
    with tempfile.TemporaryDirectory() as d:
        got = _both_reads(d, api, TA.ASSIST)
    cc = got["cross_check"]
    assert cc["status"] == "self-checked", cc["status"]          # still no independent source
    assert cc.get("agreeing_reads") == CC.AGREEING_READS, cc
    why = L.read_confirmed({"cross_check": cc, "needs_review": []}, {}, ["footprint"])
    assert why and L.AGREEING in why, why
    assert api.calls == []


def test_hold_keeps_the_part_for_a_person():
    from tests import test_ds_assistant as TA
    api = TA._api()
    with tempfile.TemporaryDirectory() as d:
        got = _both_reads(d, api, HOLD)
    cc = got["cross_check"]
    assert cc["status"] == "self-checked" and not cc.get("agreeing_reads"), cc
    assert cc.get("reads_release") is False, cc
    assert not L.read_confirmed({"cross_check": cc, "needs_review": []}, {}, ["footprint"])


def test_a_second_read_that_disagrees_still_holds():
    cc = {"status": "disagreed", "checks": [{"source": "second read", "via": "assistant", "status": "disagreed"}]}
    assert not L.read_confirmed({"cross_check": cc, "needs_review": []}, {}, ["footprint"])


def test_a_read_that_may_be_another_parts_still_waits():
    cc = {"status": "self-checked", "agreeing_reads": CC.AGREEING_READS}
    unsure = "datasheet: this PDF does not seem to name TESTPART"
    assert L.UNSURE_READ.search(unsure)
    assert not L.read_confirmed({"cross_check": cc, "needs_review": [unsure]}, {}, ["footprint"])


def test_your_assistants_drawing_read_confirms_the_symbol_only_when_release_is_on():
    job = {"data": None}
    res = {"needs_review": [], "symbol": {"pins": [{"num": "1", "name": "VCC"}]}, "spec": {}}
    import ecadlib.pin_text as PT
    old = PT.check_pdf
    PT.check_pdf = lambda *a, **k: {"status": "unchecked"}
    try:
        ok = {"status": "agreed", "why": "pins agree with the drawing", "pages": [1], "via": "assistant"}
        assert not L.read_confirmed(res, job, ["symbol"], drawn=lambda: dict(ok))
        on = dict(res, cross_check={"status": "self-checked", "reads_release": True})
        why = L.read_confirmed(on, job, ["symbol"], drawn=lambda: dict(ok))
        assert why and L.AGREEING in why, why
        off = dict(res, cross_check={"status": "self-checked", "reads_release": False})
        assert not L.read_confirmed(off, job, ["symbol"], drawn=lambda: dict(ok))
    finally:
        PT.check_pdf = old


def test_pin_names_your_assistant_agreed_on():
    rec = {"source": "second read", "via": "assistant", "status": "agreed", "disagreed": [], "agreed": ["pin_names"]}
    assert CC.pins_status([rec]) == "unchecked"                  # never an independent check of the names
    assert CC.pins_status([rec], assistant=True) == "agreed"


def test_the_setting_reads_release_by_default():
    assert CC.reads_mode({}) == "release" and CC.reads_mode({"agreeing_reads": "HOLD"}) == "hold"
    assert CC.reads_mode({"agreeing_reads": "nonsense"}) == "release"
    assert D.SETTINGS["agreeing_reads"] == "release"


def _rules_file(text):
    from ecadlib import rules as RU
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "ecadlib-rules.toml"
        f.write_text(text, encoding="utf-8")
        return RU.load(f)


def test_a_rules_file_takes_release_or_hold_and_nothing_else():
    from ecadlib import rules as RU
    assert RU.DEFAULTS["datasheet"]["agreeing_reads"] == "release"
    for v in ("release", "hold"):
        assert _rules_file(f'[datasheet]\nagreeing_reads = "{v}"\n')["datasheet"]["agreeing_reads"] == v
    try:
        _rules_file('[datasheet]\nagreeing_reads = "yes"\n')
    except RU.RulesError as e:
        assert "agreeing_reads" in str(e)
    else:
        raise AssertionError("agreeing_reads = \"yes\" was accepted")


def test_your_assistant_cannot_lift_a_persons_hold_over_mcp():
    from ecadlib import mcp_server as M
    from ecadlib.app import Workspace
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(Path(d) / "ws")
        ws.mcp_options = M.Options(confine=True)
        f = ws.root / "ecadlib.toml"
        held = '[datasheet]\nagreeing_reads = "hold"\n'
        f.write_text(held, encoding="utf-8")
        r = M.handle(ws, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "save_rules", "arguments": {"toml": '[datasheet]\nagreeing_reads = "release"\n', "overwrite": True}}})
        r = r["result"]
        assert r["isError"] and "save_rules cannot change datasheet.agreeing_reads" in r["content"][0]["text"], r
        assert f.read_text(encoding="utf-8") == held


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
