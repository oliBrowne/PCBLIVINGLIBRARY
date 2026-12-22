"""An assistant's choose_part never releases a part (MCP test 2026-12-22). Over MCP, choose_part put any candidate on a
held part that was never released (a power inductor on a 0402 resistor land, a buck chip with an op-amp's symbol) and
the part became ready, was exported, and survived a re-run: change control only guards parts released before. The pick
is now kept and built, but the part waits for a person, who releases it or picks that half themselves.
    python3 -m tests.run_all test_mcp_choice_1222"""
import json, tempfile
from pathlib import Path

from ecadlib import ai_review as AR, librarian as L, mcp_server as M, messages as MS, release_check as RC, resolve as R
from tests import test_librarian as TL
from tests.fixtures_lite import person_confirms
from tests.test_resolve import make_plan
from tests.test_resolve_ui import ANN, HDR, NOSHIELD, workspace

PART, WAITS = "FTSH-105-TEST", "your assistant picked the footprint"
SOIC = "kicad:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"


def _item(plan, part=PART):
    return next(i for i in json.loads(Path(plan).read_text()) if i["name"] == part)


def _pick(ws, bom, part=PART, kind="footprint", cid=HDR, **kw):
    return M.call_tool(ws, "choose_part", dict({"bom": bom, "part": part, "kind": kind, "candidate_id": cid}, **kw))


def test_an_assistants_pick_is_built_but_waits_for_a_person():
    with workspace() as (ws, bom, plan):
        r = _pick(ws, bom)
        assert r["chosen"]["status"] == "held" and r["ready"] == 0, r["chosen"]
        it = _item(plan)
        assert it["footprint"]["file"] and it["source"]["footprint"] == HDR      # the pick itself is kept
        (why,) = it["hold_reasons"]
        assert WAITS in why and HDR in why, why
        assert any("chosen by your assistant" in t for t in it["librarian"]["tried"]), it["librarian"]["tried"]
        assert M.call_tool(ws, "release_check", {"bom": bom})["ready"] == 0
        _pick(ws, bom)                                                          # again: still one reason, still held
        assert len(_item(plan)["hold_reasons"]) == 1


def test_a_person_releases_the_pick_or_makes_it_theirs():
    from ecadlib import confirm as CF
    with workspace() as (ws, bom, plan):
        _pick(ws, bom)
        try:
            M.call_tool(ws, "release_check", {"bom": bom, "allow": [PART]})
            raise AssertionError("released on the call's word")
        except CF.NeedsPerson:
            pass
        person_confirms(ws.root, ANN)
        assert _item(plan)["status"] == "ready", _item(plan)["hold_reasons"]
    with workspace() as (ws, bom, plan):
        _pick(ws, bom)
        r = ws.choose_part(bom, PART, "footprint", HDR, user=ANN)               # the page's Pick: a person
        assert r["chosen"]["status"] == "ready", r["chosen"]
        _pick(ws, bom)                                          # the same pick by the assistant changes nothing
        assert _item(plan)["status"] == "ready", _item(plan)["hold_reasons"]


def test_picking_the_other_half_by_a_person_does_not_clear_it():
    with workspace() as (ws, bom, plan):
        _pick(ws, bom)
        r = ws.choose_part(bom, PART, "symbol", "kicad:Connector_Generic:Conn_02x05_Odd_Even", user=ANN)
        assert r["chosen"]["status"] == "held" and any(WAITS in h for h in r["chosen"]["hold_reasons"]), r["chosen"]


def test_the_hold_survives_a_rerun_and_a_refresh():
    with tempfile.TemporaryDirectory() as d:
        _, http = TL.run(d, sources=["kicad"])
        plan = Path(d) / "out" / "plan.json"
        src = R.Sources(Path(d) / "cache", http=http)
        R.choose(plan, "NOWHERE1", "footprint", SOIC, src=src, approve=False)
        for kw in ({}, {"refresh": ["NOWHERE1"]}):
            items, _ = TL.run(d, sources=["kicad"], **kw)
            it = items["NOWHERE1"]
            assert it["source"]["footprint"] == SOIC, it["source"]
            assert sum(WAITS in v for v in it["verify"]) == 1, (kw, it["verify"])
            assert any("chosen by your assistant (kept)" in t for t in it["librarian"]["tried"]) or not kw
        R.choose(plan, "NOWHERE1", "footprint", SOIC, src=src, user=ANN)        # a person's pick ends it for good
        items, _ = TL.run(d, sources=["kicad"], refresh=["NOWHERE1"])
        assert not any(WAITS in v for v in items["NOWHERE1"].get("verify") or []), items["NOWHERE1"]["verify"]


def test_a_part_sharing_the_symbol_file_waits_too():
    """The pick rewrites a symbol file another part uses: that part would be released with the assistant's symbol."""
    with tempfile.TemporaryDirectory() as d:
        plan, src = make_plan(d)
        items = json.loads(plan.read_text())
        twin = json.loads(json.dumps(items[1]))
        twin["name"] = "FTSH-TWIN"
        plan.write_text(json.dumps(items + [twin], indent=2))
        odd = "kicad:Connector_Generic:Conn_02x05_Odd_Even"
        R.choose(plan, PART, "symbol", odd, src=src, approve=False)              # what it has: nothing to ask
        assert not _item(plan).get("verify")
        R.choose(plan, PART, "symbol", NOSHIELD, src=src, approve=False)
        R.choose(plan, PART, "symbol", odd, src=src, approve=False)
        R.choose(plan, "FTSH-TWIN", "footprint", HDR, src=src)                   # a person, the other half
        assert _item(plan, "FTSH-TWIN")["status"] == "held"
        assert any("your assistant picked the symbol" in h for h in _item(plan, "FTSH-TWIN")["hold_reasons"]), \
            _item(plan, "FTSH-TWIN")["hold_reasons"]
        R.choose(plan, PART, "symbol", NOSHIELD, src=src)                        # a person's pick of the shared file
        R.choose(plan, PART, "symbol", odd, src=src)
        assert not any(_item(plan, n).get("verify") for n in (PART, "FTSH-TWIN"))


def test_a_released_part_keeps_its_release():
    with tempfile.TemporaryDirectory() as d:
        plan, src = make_plan(d)
        R.choose(plan, PART, "footprint", HDR, src=src)
        r = R.choose(plan, PART, "symbol", NOSHIELD, src=src, approve=False)     # change control holds the change
        assert r["change"][0]["action"] == "hold" and _item(plan)["status"] == "ready", r
        assert not any(WAITS[:23] in v for v in _item(plan).get("verify") or [])


def test_the_ai_reviewer_cannot_pass_it_and_the_message_is_plain():
    with workspace() as (ws, bom, plan):
        _pick(ws, bom)
        it = _item(plan)
        assert AR.looks_only(it) is None                       # an AI may not clear what an AI picked
        e = MS.explain_all(it["hold_reasons"])[0]
        assert "assistant" in e["text"] and "datasheet" in e["fix"], e


def test_an_alternates_land_picked_by_an_assistant_is_not_a_persons():
    ln = {"altium_mpn_source": "Alternate", "footprint": "SOIC-8", "mpn": "MCP6002T-I/MS", "manufacturer": ""}
    held, _ = L.alternate_footprint(ln, {"footprint": {"chosen": True, "chosen_by": "assistant", "source": SOIC}})
    assert held and "base part's" in held, held
    held, said = L.alternate_footprint(ln, {"footprint": {"chosen": True, "source": SOIC}})
    assert held is None and "a person" in said
