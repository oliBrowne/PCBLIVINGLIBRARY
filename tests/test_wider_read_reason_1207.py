"""A free read (reader = "assistant") judged incomplete is asked again with more pages, under a new id, but that
read's request.md and its MCP handout gave no reason, so the assistant could not tell what to add. The wider read now
carries the checks' own words for what the first answer lacked.
    python3 -m tests.run_all test_wider_read_reason_1207"""
import json
import tempfile
from pathlib import Path

from ecadlib import datasheet as D, ds_assistant as DA, mcp_server as M
from tests import test_ds_assistant as TA, test_ds_route as TR

URL = "https://a/ldo.pdf"


def _read(d, api):
    rd = TR.reader(d, {URL: TR.pdf_lines(TR.ldo_pages())}, rules=TA.ASSIST)
    try:
        with TA.TB.patched(api):
            rd.read_now(rd.job("TESTLDO-H33TRG1", [(URL, "BOM")], "SOT-223-3_TabPin2"))
    except D.AssistantPending:
        return rd, True
    return rd, False


def test_the_wider_read_says_what_the_first_answer_lacked():
    api = TA._api()                                   # nothing is ever sent
    with tempfile.TemporaryDirectory() as d:
        rd, pending = _read(d, api)
        assert pending
        base = rd.assistant
        (first,) = DA.waiting(base)
        req1 = (base / first / "request.md").read_text(encoding="utf-8")
        assert "## Why this read again" not in req1, "a first read has no reason to give"
        assert "fell_short" not in DA.describe(base, base / first)
        (base / first / "answer.json").write_text(json.dumps(TR.INCOMPLETE), encoding="utf-8")
        rd, pending = _read(d, api)
        assert pending, "the incomplete answer asks for a wider read"
        (wider,) = DA.waiting(base)
        assert wider != first, (wider, first)
        info = DA.describe(base, base / wider)
        short = info.get("fell_short")
        assert short and any("body_length" in w for w in short), info
        req = (base / wider / "request.md").read_text(encoding="utf-8")
        assert "## Why this read again" in req and "judged incomplete" in req, req[:1500]
        for w in short:
            assert f"- {w}" in req, (w, req[:1500])
        blocks = M._handout(DA.handout(base, wider))
        blocks = blocks.blocks
        head = blocks[0]["text"]
        assert "fell short" in head and all(w in head for w in short), head
    assert api.calls == []
