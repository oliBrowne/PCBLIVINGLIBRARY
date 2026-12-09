"""Two answers the daily free-read MCP test (2026-12-04) saw saved and then refused at build. assistant_answer ran only
part of the parser, not the output schema: a pad_table body given as x/y/w/h was saved, then refused as "does not match
the output schema" with the field cut off. And a pad_table's round default_pad (d) beat a pad's own w x h, so a
1.8 x 0.9 shield slot became a 0.6 circle and was refused for its 1.4 drill.
    python3 -m tests.test_mcp_answer_checks_1204"""
import json

from ecadlib import datasheet as D, ds_assistant as DA, footprint_adv as FA
from tests import test_crosscheck as TC, test_datasheet_batch as TB, test_ds_assistant as TA
from tests.fixtures_lite import lite
from tests.test_mcp_assistant_reads import _body, _rpc, _waiting, _workspace

BOX = {"x": -6, "y": -3, "w": 12, "h": 6}                 # how the 12-04 answer gave the body
EDGES = {"x1": -6, "y1": -3, "x2": 6, "y2": 3}


def _with_table(body):
    return TC.first(pad_table={"unit": "mm", "y_axis": "down", "body": body})


@lite
def test_the_schema_error_names_the_field():
    msg = {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(D.to_wire(_with_table(BOX)))}]}
    try:
        D.parse_message(msg)
    except D.DatasheetError as e:
        said = str(e)
    else:
        raise AssertionError("a body given as x/y/w/h was taken")
    assert "output schema" in said and "$.package.pad_table.body" in said and "'x1'" in said, said
    D.parse_message({"stop_reason": "end_turn", "content": [{"type": "text",
                                                             "text": json.dumps(D.to_wire(_with_table(EDGES)))}]})


@lite
def test_assistant_answer_checks_the_output_schema(tmp_path, monkeypatch):
    api = TA._api()                                          # fails the test on any send
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-SECRET-123")
    ws, bom = _workspace(tmp_path)
    with TB.patched(api):
        _, wait = _waiting(ws, bom)
        w = wait["DSPART1"]
        assert w["kind"] == "first", w
        bad = _rpc(ws, [("assistant_answer", {"bom": bom, "id": w["id"], "answer": D.to_wire(_with_table(BOX))})])[1]
        text = bad["content"][0]["text"]
        assert bad["isError"] and "nothing saved" in text and "$.package.pad_table.body" in text, text
        assert "shape the output schema gives it" in text, text
        f = DA.root(ws._librarian_dir(ws._bom_path(bom))) / w["id"] / "answer.json"
        assert not f.exists()
        good = _body(_rpc(ws, [("assistant_answer", {"bom": bom, "id": w["id"],
                                                     "answer": D.to_wire(_with_table(EDGES))})])[1])
        assert good["saved"] == w["id"] and f.is_file(), good
    assert api.calls == []


@lite
def test_a_pads_own_size_beats_the_default_pad():
    rows = {p["number"]: p for p in FA._expand_table({
        "unit": "mm", "y_axis": "down", "default_pad": {"type": "tht", "d": 0.6, "drill": 0.3},
        "pads": [{"number": "SH1", "x": 0, "y": 0, "w": 1.8, "h": 0.9, "drill": 1.4, "drill_h": 0.6}],
        "arrays": [{"count": 2, "x": 0, "y": 2, "dx": 1, "w": 1.0, "h": 2.0, "first_number": 1}]})}
    sh = rows["SH1"]
    assert "d" not in sh and (sh["w"], sh["h"], sh["drill"], sh["drill_h"]) == (1.8, 0.9, 1.4, 0.6), sh
    assert "d" not in rows["2"] and (rows["2"]["w"], rows["2"]["h"], rows["2"]["drill"]) == (1.0, 2.0, 0.3), rows["2"]
    mp = FA._expand_table({"unit": "mm", "y_axis": "down",
                           "default_pad": {"type": "tht", "w": 1.8, "h": 0.9, "drill": 1.4, "drill_h": 0.6},
                           "pads": [{"number": "MP1", "x": 0, "y": 0, "d": 1.2, "drill": 0.8}]})[0]
    assert mp["d"] == 1.2 and mp["drill"] == 0.8 and not {"w", "h", "drill_h"} & set(mp), mp


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
