"""A datasheet read your own assistant made (reader = "assistant", over MCP) costs nothing, but cost.jsonl and the
review's cost table named it after the configured paid model, with that model's zero usage priced "n/a" (unknown), so
--max-total-usd refused the folder as unpriced. Its line now says "your assistant (free)", $0, how "free".
    python3 -m tests.run_all test_free_read_cost_label_1207"""
import json
import tempfile
from pathlib import Path

from ecadlib import ai_cost as AC, datasheet as D, ds_assistant as DA, ds_route as DR
from tests import test_datasheet as TD, test_ds_assistant as TA

PAID = "claude-opus-5-5"


def test_a_free_read_record_names_the_assistant_and_costs_nothing():
    msg = {"type": "message", "role": "assistant", "model": "assistant", "content": [{"type": "text", "text": "{}"}],
           "usage": {"input_tokens": 0, "output_tokens": 0}, "ecadlib": {"reader": "assistant", "file": "answer.json"}}
    r = DR.attempt_record("P", "P", PAID, msg, "sync", 6, 30, "ok")
    assert r["model"] == DR.ASSISTANT_LABEL and PAID not in json.dumps(r), r
    assert r["usd"] == 0.0 and r["how"] == "free" and r["input_tokens"] == r["output_tokens"] == 0, r
    paid = DR.attempt_record("P", "P", PAID, {"model": PAID, "usage": {"input_tokens": 1000, "output_tokens": 100}},
                             "sync", 6, 30, "ok")
    assert paid["model"] == PAID and paid["usd"] > 0 and paid["how"] == "usage", paid


def test_a_free_read_through_the_reader_is_booked_free_and_the_table_says_so():
    api = TA._api()
    with tempfile.TemporaryDirectory() as d:
        try:
            TA._read(d, api)
        except D.AssistantPending:
            pass
        (f,) = [p for p in DA.root(Path(d) / "out").iterdir() if p.is_dir()]
        (f / "answer.json").write_text(json.dumps(TD.GOOD), encoding="utf-8")
        rd, got = TA._read(d, api)
        assert got.get("spec"), got
        out = Path(d) / "out"
        recs = DR.read_ledger(out / "datasheet" / "cost.jsonl")
        assert recs, "the free read has a ledger line"
        for r in recs:
            assert r["model"] == DR.ASSISTANT_LABEL and r["usd"] == 0.0 and r["how"] == "free", r
            assert rd.model not in json.dumps(r), (rd.model, r)
        md = "\n".join(DR.review_lines(out))
        row = next(ln for ln in md.splitlines() if ln.startswith("| TESTPART"))
        assert f"| {DR.ASSISTANT_LABEL} |" in row and "| 0.0000 |" in row and "| free |" in row, row
        assert rd.model not in md and "n/a" not in row, md
        assert "read by your assistant, free" in md, md
        spent = AC.spent(out)
        assert spent["usd"] == 0 and spent["unpriced"] == 0, spent    # --max-total-usd no longer refuses the folder
    assert api.calls == []
