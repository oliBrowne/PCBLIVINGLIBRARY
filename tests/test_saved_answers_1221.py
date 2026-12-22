"""Saved datasheet answers outlive a change of the reading instructions (2026-12-21). PR #405 changed them, and only the
version before 2026-10-30 was still looked for, so every answer v0.4.1 saved (paid for, or given by the user's assistant)
was asked for again after the update."""
import json
from pathlib import Path

from ecadlib import datasheet as D, ds_assistant as DA
from tests.fixtures_lite import lite

V041 = "8245556a21cd"                                 # the version released in v0.4.1
KEY = ("ab" * 16, "claude-opus-5-5", "PART-1", "SOIC-8", [1, 4], "high")


def under(key, v):
    return key.replace(f"-{D.schema_version()}-", f"-{v}-")


def test_the_current_reading_instructions_are_in_the_history():
    now = D.schema_version()
    assert now in D.SCHEMA_HISTORY, (
        f"the reading instructions changed (schema or prompt): add \"{now}\" on top of datasheet.SCHEMA_HISTORY. Keep the "
        "older versions if their answers are still whole answers (else users pay for every read again); take them out "
        "only when those answers would build a part wrong")
    assert D.SCHEMA_HISTORY[0] == now and len(set(D.SCHEMA_HISTORY)) == len(D.SCHEMA_HISTORY)
    assert V041 in D.replayed_versions() and D.legacy_schema_version() == D.SCHEMA_HISTORY[-1]


@lite
def test_an_answer_saved_by_every_earlier_version_is_replayed(tmp_path):
    key = D.ResultCache.key(*KEY)
    for n, v in enumerate(D.replayed_versions()):
        rc = D.ResultCache(tmp_path / str(n))
        rc.put(under(key, v), {"message": {"content": [], "from": v}})
        got = rc.get(key)
        assert got and got["message"]["from"] == v and got["legacy_schema"] == v, (v, got)


@lite
def test_the_newest_saved_answer_wins_and_an_unknown_version_is_not_replayed(tmp_path):
    rc, key = D.ResultCache(tmp_path), D.ResultCache.key(*KEY)
    rc.put(under(key, "0123456789ab"), {"message": {"from": "unknown"}})
    assert rc.get(key) is None
    for v in reversed(D.SCHEMA_HISTORY):
        rc.put(under(key, v), {"message": {"from": v}})
        assert rc.get(key)["message"]["from"] == v
    assert "legacy_schema" not in rc.get(key)


@lite
def test_a_replaced_answer_is_forgotten_under_every_version(tmp_path):
    # the folder's job.json carries the key it was asked with; the run that used it cached it under today's
    rc, key = D.ResultCache(tmp_path), D.ResultCache.key(*KEY)
    for v in D.SCHEMA_HISTORY:
        rc.put(under(key, v), {"message": {"from": v}})
    assert rc.forget(under(key, V041)) and rc.get(key) is None
    assert D.every_version("not-a-request") == ["not-a-request"]


def ask(base, key, part="PART-1", text='{"package": 1}', job_part=None):
    d = Path(base) / DA._names({"part": part, "key": key})[0]
    d.mkdir(parents=True)
    (d / "job.json").write_text(json.dumps({"part": job_part or part, "key": key}), encoding="utf-8")
    if text:
        (d / "answer.json").write_text(text, encoding="utf-8")
    return d


@lite
def test_your_assistants_answer_from_before_the_update_is_used(tmp_path):
    for prefix in ("", "check-"):
        key = prefix + D.ResultCache.key(*KEY)
        job = {"part": "PART-1", "key": key}
        base = tmp_path / (prefix or "first")
        assert DA.answer(base, job) is None
        old = ask(base, under(key, V041))
        assert DA.folder(base, job) == old
        assert DA.answer(base, job)["content"][0]["text"] == '{"package": 1}'
        new = ask(base, key, text='{"package": 2}')           # answered again since: the newer answer
        assert DA.folder(base, job) == new and '2' in DA.answer(base, job)["content"][0]["text"]


@lite
def test_another_parts_or_an_unanswered_old_folder_is_not_taken(tmp_path):
    key = D.ResultCache.key(*KEY)
    job = {"part": "PART-1", "key": key}
    ask(tmp_path / "a", under(key, V041), job_part="PART-2")
    ask(tmp_path / "b", under(key, V041), text="")
    ask(tmp_path / "c", under(D.ResultCache.key(*KEY[:4], [1, 5], "high"), V041))       # other pages
    for sub in "abc":
        assert DA.answer(tmp_path / sub, job) is None, sub
        assert DA.folder(tmp_path / sub, job).name == DA._names(job)[0]


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok", n)
