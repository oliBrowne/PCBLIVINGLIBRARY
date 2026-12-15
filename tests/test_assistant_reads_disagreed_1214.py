"""A part whose two assistant reads disagree is listed in assistant_reads' not_built with the disagreement (daily MCP
test 2026-12-14: SIMCom A7670E and Silicon Labs MGM240PB32VNA3, both reads answered, both parts held as "no symbol or
footprint yet" with no reason given to the assistant)."""
from ecadlib import ds_assistant as DA
from tests.fixtures_lite import lite

SUMMARY = "second read (your assistant): pin numbers read 124 pins, second read 112 pins"


def job():
    return {"part": "A7670E", "name": "A7670E", "package": "A7670E (LTE module)", "url": "",
            "key": "219ea405f2-assistant-x", "n_pages": 74, "route": {"attempts": []},
            "body": {"system": "sys", "messages": [{"role": "user", "content": [{"type": "text", "text": "Read it."}]}]}}


def state(status="disagreed", footprint=None):
    return {"A7670E": {"footprint": footprint, "cross_check": {"status": status, "summary": SUMMARY},
                       "tried": ["kicad: no footprint for 'A7670E'",
                                 "datasheet reader: held, the cross-check disagrees (see datasheet/*.review.md)"]}}


@lite
def test_a_disagreeing_second_read_is_said_with_both_values(tmp_path):
    d = DA.request(tmp_path, job())
    (d / "answer.json").write_text("{}", encoding="utf-8")
    got = DA.rejected(tmp_path, state())
    assert len(got) == 1 and got[0]["part"] == "A7670E" and got[0]["id"] == d.name
    assert "disagrees" in got[0]["why"] and SUMMARY in got[0]["why"]


@lite
def test_a_built_part_or_an_unanswered_one_is_not_listed(tmp_path):
    d = DA.request(tmp_path, job())
    assert DA.rejected(tmp_path, state()) == []                   # no answer yet: the read waits instead
    (d / "answer.json").write_text("{}", encoding="utf-8")
    assert DA.rejected(tmp_path, state(footprint="datasheet:X")) == []
    assert DA.rejected(tmp_path, state(status="agreed")) == []
