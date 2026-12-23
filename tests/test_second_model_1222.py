"""[datasheet] second_model: a held read is read again whole by another model, and released only when second_release says so."""
import tempfile

from ecadlib import datasheet as D, librarian as L, rules as RU
from tests import test_crosscheck as TC, test_datasheet_batch as TB
from tests.test_two_reads_1222 import SOT, land

OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-6"


def rules(**kw):
    return {"datasheet": dict({"cross_check": "off", "second_model": SONNET}, **kw)}


PAGE = "Package outline dimensions D E 2.9 3.0 3.1  e 0.5  L 0.3 0.4 0.5  b 0.18 0.25 0.3  D2 1.68"        # the text the fake PDF gives: every number TC.first() reads


def opinion(second, d, rule=None, served=None, times=1):
    def by(kind, model, body):
        return TC.first() if model == OPUS else second
    api = TC.API(by)
    with TB.patched(api):
        rd = TC.reader(d, rule or rules())
        job = rd.job("TESTPART", [(TC.URL, "BOM")], TC.QFN)
        res = rd.read_now(job)
        for _ in range(times):
            v = said(rd, job, res)
    return v, api, rd


def said(rd, job, res):
    from ecadlib import pin_text as PT
    was, PT.page_texts = PT.page_texts, lambda data, limit=80: {1: PAGE}
    try:
        return rd.second_opinion(job, res)
    finally:
        PT.page_texts = was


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


def test_a_number_the_pdf_does_not_print_is_no_proof():
    global PAGE
    was, PAGE = PAGE, PAGE.replace("1.68", "")
    try:
        with tempfile.TemporaryDirectory() as d:
            v = opinion(TC.first(), d)[0]
        assert v["status"] == "unchecked" and "1.68" in v["why"][0], v
    finally:
        PAGE = was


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
    def __init__(self, status, release, model=SONNET, land="A", package=None):
        self.cfg, self.asked, self.status = {"second_model": model, "second_release": release}, 0, status
        self.land, self.package, self.strict = land, package, None

    def second_opinion(self, job, res, strict=False):
        self.asked, self.strict = self.asked + 1, strict
        if self.status == "boom":
            raise RuntimeError("x")
        return {"status": self.status, "why": ["a and b built the same"], "model": SONNET, "land": self.land,
                "package": self.package}


LAND, OTHER = land(SOT), land([("1", -1.3, 0.95, 1.0, 0.6, 0), *SOT[1:]])


def ask(reader, review=(), text=None, drawn=None, got=("footprint", "symbol"), built=LAND, source="datasheet:x"):
    run = L.Run.__new__(L.Run)
    run.reader, st = reader, {"tried": [], "land_text": built, "footprint": {"source": source}}
    old, L.pins_in_text = L.pins_in_text, lambda res, job: text or {"status": "unchecked"}
    try:
        return run.second_model_agrees(st, {"needs_review": list(review)}, {}, list(got), drawn and (lambda: drawn)), st["tried"]
    finally:
        L.pins_in_text = old


def test_released_only_when_agreed_and_told_to():
    assert ask(Stub("agreed", "release", land=LAND))[0]
    why, tried = ask(Stub("agreed", "show", land=LAND))
    assert why is None and "second model" in tried[0] and "agreed" in tried[0]       # said, nothing released
    for s in ("disagreed", "unchecked", "boom"):
        assert ask(Stub(s, "release", land=LAND))[0] is None
    s = Stub("agreed", "release", model="", land=LAND)
    assert ask(s)[0] is None and not s.asked


def test_never_against_a_source_that_says_otherwise():                 # review 2026-12-22: both reads wrong alike
    for kw in ({"text": {"status": "disagreed"}}, {"text": {"status": "agreed", "sister": True}},
               {"text": {"status": "unchecked", "doubt": "two tables"}},
               {"drawn": {"status": "disagreed", "why": "3 NC, 4 EN"}}, {"drawn": {"status": "waiting"}}):
        s = Stub("agreed", "release", land=LAND)
        assert ask(s, **kw)[0] is None and not s.asked, kw             # nor is a read bought
    s = Stub("agreed", "release", land=LAND)
    line = "the PDF at x doesn't mention TESTPART (no other link gave a PDF): check it is this part's datasheet"
    assert ask(s, [D.coded("ds.unnamed", line)])[0] is None and not s.asked


def test_the_footprint_that_goes_out_is_the_one_both_reads_give():
    assert ask(Stub("agreed", "release", land=LAND), built=OTHER)[0] is None
    assert ask(Stub("agreed", "release", land=LAND), built=None)[0] is None
    std = "standard:Package_TO_SOT_SMD:SOT-23-5"                       # or the standard package both reads identify
    assert ask(Stub("agreed", "release", land=LAND, package="SOT-23-5"), built=OTHER, source=std)[0]
    assert ask(Stub("agreed", "release", land=LAND, package="SOT-23-6"), built=OTHER, source=std)[0] is None


def test_half_a_read_is_judged_strictly():
    for got, strict in ((("footprint", "symbol"), False), (("footprint",), True), (("symbol",), True)):
        s = Stub("agreed", "release", land=LAND)
        ask(s, got=got)
        assert s.strict is strict, got


def test_nothing_is_sent_offline_or_without_a_key():
    for k, v in (("offline", True), ("cached_only", True), ("estimate_only", True), ("key", None)):
        with tempfile.TemporaryDirectory() as d:
            api = TC.API(lambda kind, m, b: TC.first())
            with TB.patched(api):
                rd = TC.reader(d, rules())
                job = rd.job("TESTPART", [(TC.URL, "BOM")], TC.QFN)
                res = rd.read_now(job)
                setattr(rd, k, v)
                got = rd.second_opinion(job, res)
            assert got["status"] == "unchecked" and len(api.sent) == 1, (k, got)


def test_off_by_default_and_the_settings_are_checked():
    assert D.SETTINGS["second_model"] == "" and D.SETTINGS["second_release"] == "show"
    assert RU.DEFAULTS["datasheet"]["second_model"] == "" and RU.DEFAULTS["datasheet"]["second_release"] == "show"


def test_a_doubt_the_cross_check_wrote_down_is_not_settled_by_a_second_model():
    """Two models that read the same pages agree on the same wrong package or drawing (review 2026-12-23)."""
    run = L.Run.__new__(L.Run)
    old, L.pins_in_text = L.pins_in_text, lambda r, j: {"status": "agreed"}
    none, web = {"status": "unchecked"}, {"prov": {"outline": [{"code": "web search"}]}}
    try:
        for cc, job, against, want in (
                (none, {}, False, True), ({"status": "self-checked", "package_doubt": "the BOM says DGK"}, {}, False, False),
                (dict(none, pins="disagreed"), {}, False, False), (dict(none, checks=[{"status": "disagreed"}]), {}, False, False),
                (dict(none, checks=[{"status": "agreed", "same_pages": "web search"}]), {}, False, False),
                (none, web, False, False), (none, {}, True, False)):
            run.reader = Stub("agreed", "release", land=LAND)
            st = {"tried": [], "land_text": LAND, "footprint": {"source": "datasheet:x"}}
            got = run.second_model_agrees(st, {"needs_review": [], "cross_check": cc}, job, ["footprint", "symbol"], None, land_against=against)
            assert bool(got) is want and run.reader.asked == int(want), (cc, job, against)
    finally:
        L.pins_in_text = old
