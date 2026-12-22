"""[datasheet] second_model: a held read is read again whole by another model, and released only when second_release says so."""
import copy, tempfile

from ecadlib import datasheet as D, librarian as L, rules as RU
from tests import test_crosscheck as TC, test_datasheet_batch as TB

OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-6"


def rules(**kw):
    return {"datasheet": dict({"cross_check": "off", "second_model": SONNET}, **kw)}


def opinion(second, d, rule=None, served=None, times=1):
    def by(kind, model, body):
        return TC.first() if model == OPUS else second
    api = TC.API(by)
    with TB.patched(api):
        rd = TC.reader(d, rule or rules())
        job = rd.job("TESTPART", [(TC.URL, "BOM")], TC.QFN)
        res = rd.read_now(job)
        for _ in range(times):
            v = rd.second_opinion(job, res)
    return v, api, rd


def test_the_other_model_reads_the_same_pages_whole_once():
    with tempfile.TemporaryDirectory() as d:
        v, api, rd = opinion(TC.first(), d, times=2)
        assert v["status"] == "agreed" and v["model"] == SONNET, v
        assert api.sent == [("read", OPUS), ("read", SONNET)]          # the second time from the cache
        a, b = (c[3]["messages"][0]["content"][0]["source"]["data"] for c in api.calls[-2:])
        assert a == b
        assert rd.committed_usd > 0


def test_a_name_or_a_size_that_differs_is_said():
    e = TC.first()
    e["pins"][3]["name"], e["pins"][4]["name"] = e["pins"][4]["name"], e["pins"][3]["name"]
    with tempfile.TemporaryDirectory() as d:
        assert opinion(e, d)[0]["status"] == "disagreed"


def test_a_refusal_or_no_other_model_is_no_proof():
    with tempfile.TemporaryDirectory() as d:
        assert opinion("refusal", d)[0]["status"] == "unchecked"
    with tempfile.TemporaryDirectory() as d:
        v, api, _ = opinion(TC.first(), d, rules(second_model=OPUS))
        assert v["status"] == "unchecked" and len(api.sent) == 1, v
    with tempfile.TemporaryDirectory() as d:
        v, api, _ = opinion(TC.first(), d, rules(second_model=""))
        assert v is None and len(api.sent) == 1


def test_the_cost_cap_holds_the_second_read_too():
    with tempfile.TemporaryDirectory() as d:
        api = TC.API(lambda k, m, b: TC.first())
        with TB.patched(api):
            rd = TC.reader(d, rules())
            job = rd.job("TESTPART", [(TC.URL, "BOM")], TC.QFN)
            res = rd.read_now(job)
            rd.set_cap(0.0001)
            v = rd.second_opinion(job, res)
        assert v["status"] == "unchecked" and len(api.sent) == 1, v


class Stub:
    def __init__(self, status, release, model=SONNET):
        self.cfg, self.asked, self.status = {"second_model": model, "second_release": release}, 0, status

    def second_opinion(self, job, res):
        self.asked += 1
        if self.status == "boom":
            raise RuntimeError("x")
        return {"status": self.status, "why": ["a and b built the same"], "model": SONNET}


def released(reader, review=()):
    run = L.Run.__new__(L.Run)
    run.reader, st = reader, {"tried": []}
    return run.second_model_agrees(st, {"needs_review": list(review)}, {}), st["tried"]


def test_released_only_when_agreed_and_told_to():
    assert released(Stub("agreed", "release"))[0]
    why, tried = released(Stub("agreed", "show"))
    assert why is None and "second model" in tried[0]                  # said, nothing released
    for s in ("disagreed", "unchecked", "boom"):
        assert released(Stub(s, "release"))[0] is None
    s = Stub("agreed", "release", model="")
    assert released(s)[0] is None and not s.asked


def test_never_for_a_pdf_that_may_be_another_parts():
    s = Stub("agreed", "release")
    line = "the PDF at x doesn't mention TESTPART (no other link gave a PDF): check it is this part's datasheet"
    assert released(s, [D.coded("ds.unnamed", line)])[0] is None and not s.asked   # nor is a read bought


def test_off_by_default_and_the_settings_are_checked():
    assert D.SETTINGS["second_model"] == "" and D.SETTINGS["second_release"] == "show"
    assert RU.DEFAULTS["datasheet"]["second_model"] == "" and RU.DEFAULTS["datasheet"]["second_release"] == "show"
