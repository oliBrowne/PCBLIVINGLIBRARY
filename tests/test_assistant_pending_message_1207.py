"""A part waiting for your assistant's datasheet read says so plainly (e2e 2026-12-07): not_built, review.md and the
librarian's "what was tried" showed the exception's raw text, "AssistantPending: waiting for your assistant to read it:
<path> (see READ_ME.md there)", with READ_ME.md one folder up and the reason a wider read was asked for left out."""
import json
import tempfile
from pathlib import Path

from ecadlib import datasheet as D, ds_assistant as DA, reports
from tests import test_datasheet as TD, test_datasheet_batch as TB, test_ds_assistant as TA, test_ds_route as TR

URL = "https://a/ldo.pdf"
ASSIST = {"datasheet": {"reader": "assistant"}}


def _read(d, data):
    with TB.patched(TA._api()):
        rd = TR.reader(d, {URL: data}, rules=ASSIST)
        return rd.read_now(rd.job("TESTLDO-H33TRG1", [(URL, "BOM")], "SOT-223-3_TabPin2"))


def _pending(d, data):
    try:
        _read(d, data)
    except D.AssistantPending as e:
        return e
    raise AssertionError("no AssistantPending")


def _plain(msg):
    assert "AssistantPending" not in msg and "READ_ME.md there" not in msg, msg
    assert "/tmp/" not in msg and "\\" not in msg and "; " not in msg, msg    # no server path, one review item


def test_a_wider_read_says_what_it_waits_for_and_why():
    data = TR.pdf_lines(TR.ldo_pages())
    with tempfile.TemporaryDirectory() as d:
        first = _pending(d, data)
        _plain(str(first))
        assert str(first).startswith("waiting for your assistant to read the datasheet (") and first.rid in str(first)
        assert "in datasheet/assistant/" in str(first), str(first)
        base = DA.root(Path(d) / "out")
        assert (base / first.rid / "request.md").is_file() and (base / DA.README).is_file()   # where it says they are
        (base / first.rid / "answer.json").write_text(json.dumps(TR.INCOMPLETE), encoding="utf-8")
        again = _pending(d, data)
        msg = str(again)
        _plain(msg)
        assert again.rid != first.rid and (base / again.rid / "request.md").is_file()
        assert msg.startswith(f"waiting for your assistant to read the datasheet again (every page, read {again.rid}"), msg
        assert f"read {first.rid})" in msg and "fell short of ecadlib's checks: unresolved: body_length" in msg, msg
        # what the librarian keeps (tried) and what assistant_reads lists (not_built) say the same sentence
        state = {"TESTLDO-H33TRG1": {"footprint": None, "tried": ["kicad: no footprint", f"datasheet: {again}"]}}
        (row,) = DA.rejected(base, state)
        assert row["id"] == first.rid and row["why"] == msg, row
        assert DA.still_waiting(base, state) == {"TESTLDO-H33TRG1"}       # still found by its open read's id
        assert reports.tried_line(f"datasheet: {again}").startswith("datasheet reader: waiting for your assistant")


def test_a_state_from_before_drops_the_class_name():
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        f = base / "P1-0123456789-abcdef01"
        f.mkdir()
        (f / "job.json").write_text(json.dumps({"part": "P1", "name": "P1", "key": "k"}), encoding="utf-8")
        (f / "answer.json").write_text(json.dumps(TD.GOOD), encoding="utf-8")
        old = "datasheet: failed (AssistantPending: waiting for your assistant to read it: P1-x (see READ_ME.md there))"
        (row,) = DA.rejected(base, {"P1": {"footprint": None, "tried": [old]}})
        assert row["why"].startswith("waiting for your assistant to read it: P1-x"), row


def test_the_librarian_says_waiting_not_failed():
    with tempfile.TemporaryDirectory() as d:
        items, _, _ = TB.run2(d, TA._api(), reader_kw={"batch": False, "rules": ASSIST})
        tried = items["DSPART1"]["librarian"]["tried"]
        line = next(t for t in tried if t.startswith("datasheet: "))
        assert line.startswith("datasheet: waiting for your assistant to read the datasheet ("), tried
        _plain(line)

