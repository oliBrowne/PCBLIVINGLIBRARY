"""Two assistant reads that disagreed cannot be edited into agreement (MCP test 2026-12-22). A second read that had been
compared and disagreed could be changed with assistant_answer replace true to say what the first read says; the pair
then counted as "two agreeing reads" and released the part ([datasheet] agreeing_reads = "release"). A compared,
disagreeing answer now stays as it is. When the first read was the wrong one it can be corrected, and a new second read
is asked, once.
    python3 -m tests.run_all test_mcp_disagreed_reads_1222"""
import json, tempfile
from pathlib import Path

from ecadlib import crosscheck as CC, datasheet as D, ds_assistant as DA, pin_drawing as PD
from tests import test_assistant_second_read_1123 as AS, test_crosscheck as TC, test_ds_assistant as TA
from tests.fixtures_lite import lite


def _again(d, api):
    """The next librarian run: replaced answers forgotten, then the read made again -> its cross-check record."""
    base = DA.root(Path(d) / "out")
    DA.forget_replaced(base, D.ResultCache(Path(d) / "cache"))
    try:
        return TA._read(d, api)[1]["cross_check"]
    except D.DatasheetError as e:
        return getattr(e, "cross_check", None) or getattr(e, "cc", None) or {"status": "disagreed", "why": str(e)}


def _disagreed(d, api, pitch=0.65):
    """First read answered, second read answered with another pitch, compared -> (base, first folder, check folder)."""
    f = AS._first_answered(d, api)
    TA._read(d, api)
    (c,) = AS._check_folders(d)
    (c / "answer.json").write_text(json.dumps(TC.check_answer(pitch=pitch)), encoding="utf-8")
    assert _again(d, api)["status"] == "disagreed"
    return DA.root(Path(d) / "out"), f, c


def _refused(fn):
    try:
        fn()
    except ValueError as e:
        return str(e)
    raise AssertionError("the answer was replaced")


def test_a_disagreeing_second_read_cannot_be_replaced():
    api = TA._api()
    with tempfile.TemporaryDirectory() as d:
        base, _, c = _disagreed(d, api)
        was = (c / "answer.json").read_text()
        said = _refused(lambda: DA.save_answer(base, c.name, TC.check_answer(), replace=True))
        assert "disagree" in said and "first read" in said and "person" in said, said
        assert (c / "answer.json").read_text() == was
        # the file changed behind ecadlib's back, marked replaced: the compared answer still counts
        (c / "answer.json").write_text(json.dumps(TC.check_answer()), encoding="utf-8")
        (c / DA.REPLACED).write_text("x")
        assert _again(d, api)["status"] == "disagreed"


def test_an_answer_not_compared_yet_can_still_be_fixed():
    api = TA._api()
    with tempfile.TemporaryDirectory() as d:
        AS._first_answered(d, api)
        TA._read(d, api)
        (c,) = AS._check_folders(d)
        base = DA.root(Path(d) / "out")
        DA.save_answer(base, c.name, TC.check_answer(pitch=0.65))
        DA.save_answer(base, c.name, TC.check_answer(), replace=True)
        assert _again(d, api).get("agreeing_reads") == CC.AGREEING_READS


def _correct(f, pitch):
    """The first read's answer corrected by its assistant (assistant_answer replace)."""
    fixed = TC.first()
    fixed["package"]["pitch"] = dict(fixed["package"]["pitch"], nom=pitch)
    (f / "answer.json").write_text(json.dumps(fixed), encoding="utf-8")
    (f / DA.REPLACED).write_text("x")


def test_a_corrected_first_read_gets_one_new_second_read():
    api = TA._api()
    with tempfile.TemporaryDirectory() as d:
        base, f, c = _disagreed(d, api, pitch=0.55)
        _correct(f, 0.55)
        cc = _again(d, api)                                      # the old second read would agree with it now
        assert not cc.get("agreeing_reads"), cc
        new = [p for p in AS._check_folders(d) if p != c]
        assert len(new) == 1 and new[0].name in DA.waiting(base), (new, cc)
        (new[0] / "answer.json").write_text(json.dumps(TC.check_answer(pitch=0.55)), encoding="utf-8")
        assert _again(d, api).get("agreeing_reads") == CC.AGREEING_READS
        _correct(f, 0.5)                                         # back to what it said first: that pair disagreed
        assert _again(d, api)["status"] == "disagreed"


def test_after_two_disagreements_a_person_decides():
    api = TA._api()
    with tempfile.TemporaryDirectory() as d:
        base, f, c = _disagreed(d, api)
        for pitch in (0.55, 0.45):
            _correct(f, pitch)
            cc = _again(d, api)
            for p in AS._check_folders(d):
                if p.name in DA.waiting(base):
                    (p / "answer.json").write_text(json.dumps(TC.check_answer()), encoding="utf-8")
                    cc = _again(d, api)
        assert len(AS._check_folders(d)) == 2 and not cc.get("agreeing_reads"), cc
        assert "a person" in json.dumps(cc), cc


@lite
def test_the_reason_says_what_can_be_done(tmp_path):
    from tests import test_assistant_reads_disagreed_1214 as TD
    d = DA.request(tmp_path, TD.job())
    (d / "answer.json").write_text("{}", encoding="utf-8")
    (got,) = DA.rejected(tmp_path, TD.state())
    assert "correct the first read" in got["why"] and "person" in got["why"], got["why"]


def test_a_pin_drawing_read_that_disagreed_is_kept_too():
    """PD.confirm: the answer that disagreed with the symbol cannot be changed to match it."""
    from unittest import mock
    import ecadlib.pdf_render as PR
    said = {"v": "disagreed"}
    with tempfile.TemporaryDirectory() as d:
        class R:
            cfg, model, effort, assistant = {}, "m", None, Path(d) / "a"
            results = D.ResultCache(Path(d) / "cache")
            asked = []

            def pin_drawing_message(self, job, model, headers, body, key, n):
                self.asked.append(key)
                self.results.put(key, {"key": key, "via": "assistant", "message": {}})
                f = DA.folder(self.assistant, dict(job, key=key))
                f.mkdir(parents=True, exist_ok=True)
                (f / "answer.json").write_text("{}")
                return {}
        job = {"data": b"%PDF", "part": "P1"}
        ask = lambda name: PD.confirm(R(), job, {"symbol": {"pins": [{"num": "1", "name": name}]}}, "ic", [])
        with mock.patch.multiple(PD, pages=lambda *a, **k: [1], parse=lambda m: {},
                                 judge=lambda *a, **k: {"status": said["v"]}), \
                mock.patch.object(PR, "render_png", lambda *a: b"png"):
            assert ask("A")["status"] == "disagreed"
            assert (DA.folder(R.assistant, dict(job, key=R.asked[0])) / DA.COMPARED).is_file()
            said["v"] = "agreed"
            ask("B")                                     # the symbol's pins corrected: asked again, under a new key
            assert R.asked[1] == R.asked[0] + "r2", R.asked
