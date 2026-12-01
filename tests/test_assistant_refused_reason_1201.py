"""Your assistant is told why its earlier answer was refused (MCP test 2026-12-01: STM32G071RBT6 read twice with the
land's 10.30 mm taken as centre to centre; both answers failed the land checks, and the route asked for 40 pages
"without saying why", so the host gave up). A paid read gets these reasons in its feedback turn."""
import json

from ecadlib import ds_assistant as DA
from tests.fixtures_lite import lite

WHY = ["land pattern: the row pads (1.2 x 0.3 mm at 5.15) would not solder the lead read from the same drawing: "
       "outer end at 5.75 mm, short of the lead tip at 5.9"]


def job(attempts=()):
    return {"part": "STM32G071RBT6", "name": "STM32G071RBT6", "package": "STM32G071RBT6 (LQFP-64)",
            "url": "https://example.com/stm32g071.pdf", "key": "a83ee1377da65257-assistant-x-" + str(len(attempts)),
            "n_pages": 143, "route": {"attempts": list(attempts)},
            "body": {"system": "sys", "messages": [{"role": "user", "content": [{"type": "text", "text": "Read it."}]}]}}


@lite
def test_the_next_read_says_why_the_earlier_answer_was_refused(tmp_path):
    j = job([{"model": "assistant", "pages": 11, "verdict": "failed", "why": WHY},
             {"model": "assistant", "pages": 18, "verdict": "ok", "why": []}])
    d = DA.request(tmp_path, j)
    md = (d / "request.md").read_text(encoding="utf-8")
    assert "Your earlier answer was refused" in md and "earlier read (11 pages, failed): " + WHY[0] in md
    assert "18 pages" not in md                               # an answer that passed is not listed
    assert DA.same_request(d, j)                              # the folder is still this request's
    info = DA.describe(tmp_path, d)
    assert info["earlier_answer_refused"] == WHY
    assert json.loads((d / "job.json").read_text(encoding="utf-8"))["refused_before"][0]["pages"] == 11


@lite
def test_a_first_read_says_nothing_of_the_kind(tmp_path):
    d = DA.request(tmp_path, job())
    assert "earlier answer" not in (d / "request.md").read_text(encoding="utf-8")
    assert "earlier_answer_refused" not in DA.describe(tmp_path, d)
    assert "refused_before" not in json.loads((d / "job.json").read_text(encoding="utf-8"))


@lite
def test_not_built_leaves_out_a_part_whose_next_read_waits(tmp_path):
    d = DA.request(tmp_path, job())
    (d / "answer.json").write_text("{}", encoding="utf-8")
    pending = {"STM32G071RBT6": {"footprint": None, "tried": [
        "datasheet: failed (AssistantPending: waiting for your assistant to read it: somewhere)"]}}
    assert DA.rejected(tmp_path, pending) == []               # the waiting read carries the reasons instead
    failed = {"STM32G071RBT6": {"footprint": None, "tried": ["datasheet: failed (DatasheetError: pin count 63)"]}}
    assert DA.rejected(tmp_path, failed) == [{"part": "STM32G071RBT6", "id": d.name, "why": "pin count 63"}]
