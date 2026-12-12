"""A read holds a few picked pages, numbered 1-N here. A host that asked for a datasheet page outside it (page 19 of
MAX3221E's 6-page read, free 30-part batch 2026-12-12) was told only "this read has pages 1-6", with no word on
which datasheet pages those are or what to do about the one it wanted."""
import tempfile
from pathlib import Path

from ecadlib import ds_assistant as DA
from tests.test_assistant_zooms_1207 import _pdf, WORDS, LETTER


def _refusal(job_extra):
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        job = {"part": "PAGETEST", "name": "PAGETEST", "package": "PAGETEST", "url": "", "key": "k1",
               "data": _pdf([(WORDS, LETTER)] * 3)}
        job.update(job_extra)
        f = DA.request(base, job)
        try:
            DA.handout(base, f.name, pages="19")
        except ValueError as e:
            return str(e)
        raise AssertionError("a page outside the read was not refused")


def test_the_refusal_names_the_datasheet_pages_the_read_holds():
    msg = _refusal({"offset": [1, 6, 18]})
    assert "this read has pages 1-3 (datasheet pages 1, 6, 18)" in msg, msg
    assert "answer from these pages" in msg and "wider read" in msg, msg


def test_a_read_of_the_first_pages_says_what_to_do_too():
    msg = _refusal({})
    assert "this read has pages 1-3;" in msg and "datasheet pages" not in msg, msg
    assert "answer from these pages" in msg, msg
