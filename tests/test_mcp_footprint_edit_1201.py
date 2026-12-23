"""edit_footprint over MCP (2026-12-01). A held through-hole part whose datasheet prints no hole says "confirm it with
`ecadlib fp-edit ... hole`" (Oliver 2026-10-23: hold, suggest IPC-2222, release once a person confirms it). An assistant
with only MCP (Claude Desktop, no shell) could not reach that step: five of 31 parts in the Desktop-style test stopped
there. The tool shows the pad table and asks the person for the edit on the ecadlib page, as approve_part does; it
never saves an edit by itself.
    python3 -m tests.test_mcp_footprint_edit_1201"""
import hashlib, json

from ecadlib import confirm as CF, fp_edit as FE
from ecadlib.fsutil import plain_stem
from tests.fixtures_lite import lite
from tests.test_ipc_hole_1023 import kbu
from tests.test_security1123_approvals import ANN, _answer, _call, _demo


def _held_tht(ws, bom, part):
    """Give the plan's held part a datasheet answer: a KBU4A-like bridge whose holes the datasheet does not print."""
    plan = ws._plan(bom)[1]
    d = plan.parent / "datasheet"
    d.mkdir(exist_ok=True)
    own = f"{plain_stem(part)}-{hashlib.sha1(str(part).encode()).hexdigest()[:6]}"
    pins = [{"num": str(i + 1), "name": n} for i, n in enumerate(["+", "~1", "~2", "-"])]
    (d / f"{own}.symbol.json").write_text(json.dumps({"name": part, "footprint": "KBU", "pins": pins}))
    (d / "KBU.package.json").write_text(json.dumps(kbu()))
    return plan


@lite
def test_show_lists_the_pad_table_and_asks_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    _held_tht(ws, bom, part)
    err, t = _call(ws, "edit_footprint", bom=bom, part=part)
    assert not err, t
    assert t["footprint"] == "KBU" and len(t["pads"]) == 4 and t["next"], t
    assert not CF.pending(ws.root)


@lite
def test_a_hole_is_asked_of_the_person_and_saved_as_them(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    plan = _held_tht(ws, bom, part)
    err, text = _call(ws, "edit_footprint", bom=bom, part=part, action="hole")      # the IPC-2222 suggestion
    assert err and "Not saved" in text and "ecadlib page" in text and "librarian_run" in text, text
    assert FE.load(plan.parent) == {}                                                # nothing saved by the call
    reqs = [r for r in CF.pending(ws.root) if r["kind"] == "footprint_edit"]
    assert len(reqs) == 1 and reqs[0]["show"]["value"] == 1.5 and reqs[0]["show"]["part"] == part, reqs
    from ecadlib.ui import server as S
    shown = next(w for w in S.confirm_list(ws.root)["waiting"] if w["id"] == reqs[0]["id"])
    assert any("hole 1.5 mm" in line for line in shown["lines"]) and "hole 1.5 mm" in shown["asks"], shown
    assert _answer(ws.root, reqs[0]["id"], "yes", ANN) == 0
    saved = FE.load(plan.parent)[part]
    assert saved["hole"] == 1.5 and "Ann Lee" in saved["by"], saved
    assert not CF.pending(ws.root)
    err, t = _call(ws, "edit_footprint", bom=bom, part=part, action="hole")         # asked again: already saved
    assert not err and t["ok"] and "hole confirmed by hand: 1.5 mm" in " ".join(t["notes"]), t
    assert "librarian_run" in t["next"]


@lite
def test_rename_and_same_net_are_asked_too_and_bad_input_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    plan = _held_tht(ws, bom, part)
    err, text = _call(ws, "edit_footprint", bom=bom, part=part, action="rename", pairs=["4=5"])
    assert err and "Not saved" in text, text
    err, text = _call(ws, "edit_footprint", bom=bom, part=part, action="same_net", groups=["1,4"])
    assert err and "Not saved" in text, text
    assert {r["show"]["edit"] for r in CF.pending(ws.root)} == {"rename", "same-net"}
    for bad in ({"action": "hole", "mm": 50}, {"action": "hole", "mm": True}, {"action": "rename", "pairs": ["T"]},
                {"action": "same_net", "groups": ["1"]}, {"action": "drill"},
                # one item that reads as several: the page would show two edits and the yes save another (review
                # 2026-12-01: "1=9, 2=8" renamed pad 1 to "9, 2=8"; "1,2; 3,4" joined pads 1 and 4); and a side left
                # empty, which the page offered and the yes then failed on
                {"action": "rename", "pairs": ["1=9, 2=8"]}, {"action": "rename", "pairs": ["=7"]},
                {"action": "rename", "pairs": ["T="]}, {"action": "same_net", "groups": ["1,2; 3,4"]}):
        err, text = _call(ws, "edit_footprint", bom=bom, part=part, **bad)
        assert err and "Not saved" not in str(text), (bad, text)
    err, text = _call(ws, "edit_footprint", bom=bom, part="NOPE")
    assert err and "no part" in text, text
    assert FE.load(plan.parent) == {} and len(CF.pending(ws.root)) == 2


@lite
def test_a_part_with_no_datasheet_answer_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    err, text = _call(ws, "edit_footprint", bom=bom, part=part)
    assert err and "no datasheet footprint" in text, text



@lite
def test_the_page_says_each_edit_as_the_yes_saves_it(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    plan = _held_tht(ws, bom, part)
    _call(ws, "edit_footprint", bom=bom, part=part, action="rename", pairs=["4=5", " 3 = 6 "])
    _call(ws, "edit_footprint", bom=bom, part=part, action="same_net", groups=["1, 4", "2,3"])
    from ecadlib.ui import server as S
    asks = {w["id"]: w["asks"] for w in S.confirm_list(ws.root)["waiting"]}
    reqs = {r["show"]["edit"]: r["id"] for r in CF.pending(ws.root)}
    assert "renumber pad 4 as 5 and pad 3 as 6" in asks[reqs["rename"]], asks
    assert "put pads 1 and 4 on one net; put pads 2 and 3 on one net" in asks[reqs["same-net"]], asks
    for rid in reqs.values():
        assert _answer(ws.root, rid, "yes", ANN) == 0
    saved = FE.load(plan.parent)[part]
    assert saved["rename"] == {"4": "5", "3": "6"} and saved["same_net"] == [["1", "5"], ["2", "6"]], saved
    assert not CF.pending(ws.root)


@lite
def test_a_rename_and_a_same_net_asked_together_can_be_allowed_in_either_order(tmp_path, monkeypatch):
    # the group kept the old numbers: with the rename allowed first it named pads that were gone, was saved and did
    # nothing; and a swap (1 and 4) would have joined other pads than the ones asked for
    from ecadlib.ui import server as S
    for n, order in enumerate((("rename", "same-net"), ("same-net", "rename"))):
        for m, (pairs, new) in enumerate(((["4=5", "3=6"], ["1", "5"]), (["1=2", "2=1"], ["2", "4"]))):
            home = tmp_path / f"{n}{m}"
            home.mkdir()
            monkeypatch.setenv("ECADLIB_HOME", str(home / "home"))
            ws, bom, part = _demo(home)
            plan = _held_tht(ws, bom, part)
            _call(ws, "edit_footprint", bom=bom, part=part, action="rename", pairs=pairs)
            _call(ws, "edit_footprint", bom=bom, part=part, action="same_net", groups=["1,4"])
            reqs = {r["show"]["edit"]: r["id"] for r in CF.pending(ws.root)}
            for i, edit in enumerate(order):
                asked = next(w["asks"] for w in S.confirm_list(ws.root)["waiting"] if w["id"] == reqs[edit])
                if edit == "same-net":           # the person reads the numbers the pads have when they answer
                    assert ("put pads 1 and 4 on one net" if i == 0 else f"put pads {new[0]} and {new[1]} on one net") in asked, asked
                assert _answer(ws.root, reqs[edit], "yes", ANN) == 0, (order, pairs)
            table = FE.table(plan, part)
            assert [sorted(g) for g in table["same_net"]] == [new], (order, pairs, table["same_net"])
            assert set(new) <= {p["num"] for p in table["pads"]}, table["pads"]


@lite
def test_a_pad_that_is_not_there_is_said_before_the_person_is_asked(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    _held_tht(ws, bom, part)
    err, text = _call(ws, "edit_footprint", bom=bom, part=part, action="same_net", groups=["1,9"])
    assert err and "has no pad 9" in text and "its pads: 1, 2, 3, 4" in text, text
    assert not CF.pending(ws.root)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
