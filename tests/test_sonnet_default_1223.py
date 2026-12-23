"""Claude Sonnet 5.6 is the default model (2026-12-23; Claude Opus 5.5 before). What Opus answered when it was the
default is paid for: a run where nobody picked a model still uses it, and asks Sonnet only what was never asked."""
import json
import tempfile
from pathlib import Path
from unittest import mock

from ecadlib import ai_cost as AC, datasheet as D, drawing_read as DR, ds_assistant as DA, easy_setup as ES, llm as LL, rules as RU, \
    visual_check as V
from tests import test_crosscheck as TC, test_datasheet_batch as TB, test_drawing_check_1222 as TD, test_visual_check as TV

SONNET, OPUS = "claude-sonnet-5-6", "claude-opus-5-5"
OFF = {"datasheet": {"cross_check": "off"}}


def _api():
    return TC.API(lambda kind, model, body: TC.first() if kind == "read" else TC.check_answer())


def _nothing():
    def no(kind, model, body):
        raise AssertionError(f"paid for again: {kind} {model}")
    return TC.API(no)


def _as_before(d, api, rules=None):
    """A run of the ecadlib whose default was Opus 5.5."""
    with mock.patch.object(D, "MODEL", OPUS), mock.patch.object(LL, "ANTHROPIC_MODEL", OPUS), \
            mock.patch.object(D, "EARLIER_MODELS", ()), mock.patch.dict(D.SETTINGS, model=OPUS), \
            mock.patch.dict(RU.DEFAULTS["datasheet"], model=OPUS):
        return TC.read(d, api, rules)


def test_the_default_is_sonnet_everywhere_and_priced_as_sonnet():
    assert D.MODEL == LL.ANTHROPIC_MODEL == D.SETTINGS["model"] == RU.DEFAULTS["datasheet"]["model"] == SONNET
    assert ES.PROVIDERS[0][4][0] == (SONNET, "the default") and ES.current_ai({}) == ("anthropic", SONNET)
    assert ES._provider("openrouter")[4][0][0] == "anthropic/claude-sonnet-5.6"
    assert OPUS in [m for m, _ in ES.PROVIDERS[0][4]]                 # still there to pick
    assert LL.endpoint(None)["model"] == LL.endpoint(None, "proof")["model"] == V._settings(None)["model"] == SONNET
    assert D.PRICES[SONNET] == (2.0, 10.0)
    assert AC.looks_cost(["a"], None) == AC.looks_cost(["a"], SONNET) and AC.looks_cost(["a"], None)[0] < AC.looks_cost(["a"], OPUS)[0]


def test_a_new_part_is_read_and_checked_by_sonnet():
    api = _api()
    with tempfile.TemporaryDirectory() as d:
        TC.read(d, api)
    assert api.sent == [("read", SONNET), ("check", SONNET)]


def test_what_opus_answered_as_the_default_is_not_paid_for_again():
    api = _api()
    with tempfile.TemporaryDirectory() as d:
        was = _as_before(d, api)
        assert api.sent == [("read", OPUS), ("check", OPUS)]
        got = TC.read(d, _nothing())
        assert got["sidecar"]["model"] == OPUS                        # the part says who really read it
        assert got["spec"] == was["spec"] and got["sidecar"]["cross_check"]["status"] == "agreed"
        with TB.patched(_nothing()):
            rd = TC.reader(d)
            est = rd.estimate([rd.job("TESTPART", [(TC.URL, "BOM")], TC.QFN)])
            assert rd.results.get(rd.job("TESTPART", [(TC.URL, "BOM")], TC.QFN)["key"]) and est
        other = _api()
        TC.read(d, other, part="OTHERPART")
        assert other.sent[0] == ("read", SONNET)                      # never asked before: the new default


def test_a_model_picked_for_the_run_is_asked():
    with tempfile.TemporaryDirectory() as d:
        _as_before(d, _api(), OFF)
        for kw, want in (({"model": SONNET}, SONNET), ({"rules": {"datasheet": {"cross_check": "off", "model": "claude-haiku-5-5"}}},
                                                       "claude-haiku-5-5")):
            api = _api()
            TC.read(d, api, **{"rules": OFF, **kw})
            assert api.sent == [("read", want)], kw
        assert TC.read(d, _nothing(), OFF)["sidecar"]["model"] == SONNET      # and its answer is the one used from then on


def test_sonnet_as_the_second_model_still_backs_what_opus_read():
    """Stress test 12-23: Opus read a part and Sonnet, the second model, agreed. Sonnet's answer was then taken as the first
    read, nothing was left to confirm it and the released part was held."""
    from tests import test_second_model_1222 as TS
    rules = {"datasheet": {"cross_check": "off", "second_model": SONNET}}

    def run(api):
        with TB.patched(api):
            told = []
            rd = TC.reader(d, rules, log=told.append)
            job = rd.job("TESTPART", [(TC.URL, "BOM")], TC.QFN)
            res = rd.read_now(job)
            return res, TS.said(rd, job, res), " ".join(map(str, told))
    with tempfile.TemporaryDirectory() as d:
        _as_before(d, _api(), rules)
        with TB.patched(_api()):                                     # what Sonnet, the second model then, answered
            rd = TC.reader(d, rules, model=SONNET)
            rd.read_now(rd.job("TESTPART", [(TC.URL, "BOM")], TC.QFN))
        res, v, told = run(_nothing())
        assert res["sidecar"]["model"] == OPUS and v["status"] == "agreed" and v["model"] == SONNET, v
        assert "no second opinion on new parts" in told
        assert "second opinion" not in " ".join(map(str, _told(d, OFF))) and "second opinion" not in " ".join(
            map(str, _told(d, {"datasheet": {"second_model": OPUS}})))


def _told(d, rules):
    told = []
    TC.reader(d, rules, log=told.append)
    return told


def test_a_batch_on_its_way_under_opus_is_collected_not_sent_again():
    api = TB.FakeAPI(polls=0)
    with tempfile.TemporaryDirectory() as d, TB.patched(api):
        http = TB.PdfHTTP({"https://a/ds.pdf": TB.PDF})
        link = [("https://a/ds.pdf", "BOM")]
        rd = D.Reader(d, d, key=TB.KEY, http=http, batch=True, wait=False, log=None, model=OPUS, rules=OFF)
        rd.submit(rd.job("TESTPART", link, "RGT"))
        try:
            rd.flush()
        except D.DatasheetError:
            pass
        assert len([c for c in api.calls if c[0] == "POST" and c[1].endswith("/batches")]) == 1
        rd = D.Reader(d, d, key=TB.KEY, http=http, batch=True, log=None, poll=0, sleep=lambda s: None, rules=OFF)
        j = rd.job("TESTPART", link, "RGT")
        assert j["model"] == OPUS
        rd.submit(j)
        rd.flush()
        assert len([c for c in api.calls if c[0] == "POST" and c[1].endswith("/batches")]) == 1
        assert rd.cached(rd.job("TESTPART", link, "RGT"))


def test_your_assistants_folder_keeps_its_answer():
    rules = {"datasheet": {"reader": "assistant", "cross_check": "off"}}
    with tempfile.TemporaryDirectory() as d:
        try:
            _as_before(d, _nothing(), rules)
            raise AssertionError("no AssistantPending")
        except D.AssistantPending:
            pass
        (f,) = [p for p in DA.root(Path(d) / "out").iterdir() if p.is_dir()]
        (f / "answer.json").write_text(json.dumps(TC.first()), encoding="utf-8")
        assert TC.read(d, _nothing(), rules)["spec"]
        assert [p for p in DA.root(Path(d) / "out").iterdir() if p.is_dir()] == [f]        # no second request for it


def test_a_look_at_the_drawing_opus_made_is_used():
    from ecadlib import pdf_render as PR
    texts = ["cover", "electrical", "text", "more", "Package outline", "EXAMPLE BOARD LAYOUT land pattern example"]
    job = {"data": b"%PDF-x", "part": "NE555DR"}
    with tempfile.TemporaryDirectory() as d, mock.patch.object(PR, "render_png", lambda pdf, p, dpi=110, **k: b"png%d" % p), \
            mock.patch.object(D.Reader, "_page_texts", lambda self, data, digest: texts):
        def look(model=None, rules=None):
            rd, asked = TC.reader(d, rules, model=model), []

            def answer(job, model, headers, body, key, *a, **k):
                rec = rd.results.get_check(key)
                if not rec:
                    asked.append(model)
                    rd.results.put(key, {"key": key, "part": job["part"], "message": TD.message(TD.answer())})
                return rd.results.get_check(key)["message"]
            rd.pin_drawing_message = answer
            assert DR.read(rd, job, "SOIC-8")["status"] == "read"
            return asked
        assert look(OPUS) == [OPUS]
        assert look() == []                                          # nobody picked a model: Opus's look is there
        assert look(rules={"datasheet": {"cross_check_model": SONNET}}) == [SONNET]     # picked for the checks: asked
        job["part"] = "OTHER"
        assert look() == [SONNET]


def test_a_pinout_drawing_opus_read_is_used():
    from ecadlib import pdf_render as PR, pin_drawing as PD
    res = {"symbol": {"pins": [{"num": "1", "name": "VCC"}]}}
    job = {"data": b"%PDF-x", "part": "NE555DR"}
    said = {"status": "unchecked", "why": "judged", "placed": ()}
    with tempfile.TemporaryDirectory() as d, mock.patch.object(PR, "render_png", lambda pdf, p, dpi=110, **k: b"png"), \
            mock.patch.object(PD, "Pages", lambda *a, **k: None), mock.patch.object(PD, "pages", lambda *a, **k: [1]), \
            mock.patch.object(PD, "parse", lambda m: m), mock.patch.object(PD, "judge", lambda *a, **k: dict(said)):
        def read(model=None):
            rd, asked = TC.reader(d, model=model), []

            def answer(job, model, headers, body, key, *a, **k):
                if not rd.results.get_check(key):
                    asked.append((model, body["model"]))
                    rd.results.put(key, {"key": key, "part": job["part"], "message": {}})
                return {}
            rd.pin_drawing_message = answer
            assert PD.confirm(rd, job, res, "soic", ["SOIC-8"])["why"] == "judged"
            return asked
        assert read(OPUS) == [(OPUS, OPUS)] and read() == [] and read(SONNET) == [(SONNET, SONNET)]


def test_a_visual_check_opus_made_is_used():
    calls = []
    with TV.setup() as d, mock.patch.object(D.requests, "post", TV.fake_post(TV.message(TV.answer()), calls)):
        V.prove(TV.item(d), d, {"agent": {"proof": {"model": OPUS}}, "_file": None}, out_dir=d / "out")
        b = V.prove(TV.item(d), d, None, out_dir=d / "out")
        assert len(calls) == 1 and b["cached"] and b["model"] == OPUS
        V.prove(TV.item(d), d, {"agent": {"proof": {"model": SONNET}}, "_file": None}, out_dir=d / "out")
        assert len(calls) == 2 and calls[1]["body"]["model"] == SONNET


def test_the_command_for_one_pdf_uses_opus_answer_too():
    api = TB.FakeAPI()
    with tempfile.TemporaryDirectory() as d, TB.patched(api), mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": TB.KEY}):
        f = Path(d) / "t.pdf"
        f.write_bytes(TB.PDF)
        run = [str(f), "--part", "TESTPART", "--package", "RGT", "-o", d + "/o"]
        assert D.main(run + ["--model", OPUS]) == 0 and D.main(run) == 0
        assert [c[3]["model"] for c in api.of("/v1/messages")] == [OPUS]
        assert D.main(run + ["--model", SONNET]) == 0
        assert [c[3]["model"] for c in api.of("/v1/messages")] == [OPUS, SONNET]


def test_settings_files_keep_meaning_what_they_meant():
    ep = lambda r: LL.endpoint(RU.load(r))["model"]
    assert ep({"datasheet": {"model": OPUS}}) == OPUS                                # picked: kept
    assert ep({"ai": {"model": "claude-haiku-5-5"}}) == "claude-haiku-5-5"
    # the old default written out in [datasheet] never won over [ai] model, and still does not
    assert ep({"datasheet": {"model": OPUS}, "ai": {"model": "claude-haiku-5-5"}}) == "claude-haiku-5-5"
    # Sonnet written there by a person did
    assert ep({"datasheet": {"model": SONNET}, "ai": {"model": OPUS}}) == SONNET
    # a copy of `ecadlib rules show` names every setting: Claude's name never goes to another provider
    for prov, m in (("openai", "gpt-6.2-sol"), ("ollama", "qwen2.5vl:7b")):
        assert ep({"ai": {"provider": prov, "model": m}}) == m
        assert ep({"datasheet": {"model": SONNET}, "ai": {"provider": prov, "model": m}}) == m
    try:
        ep({"datasheet": {"model": SONNET}, "ai": {"provider": "openai"}})
        raise AssertionError("sent to OpenAI")
    except LL.AIConfigError as e:
        assert "set [ai] model" in str(e)


def test_an_accuracy_run_never_scores_opus_answers_as_sonnets():
    from ecadlib.eval import runner as R
    with tempfile.TemporaryDirectory() as d:
        assert R.EvalReader(Path(d) / "o", Path(d) / "c", None, None, None, log=None).before == ()
        assert TC.reader(d).before == (OPUS,) and TC.reader(d, model=SONNET).before == ()
