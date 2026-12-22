"""Models of December 2026: Claude Opus 5.6 / Fable 5.2 priced and set up like their siblings, the stop reason
"schema_enforcement_failed" (an answer that never fitted the form), and the other providers' current names and prices."""
import tempfile
from unittest import mock

from ecadlib import costs as C, datasheet as D, ds_route as DR, ds_search as WS, easy_setup as ES
from ecadlib.llm import profiles as PR, rails as R, run as LR, sampling as SM

from tests import test_datasheet as TD

NEW = ("claude-opus-5-6", "claude-fable-5-2", "claude-sonnet-5-6")


def price(m):
    if m in D.PRICES:
        return D.PRICES[m]
    got = PR.builtin(m)[0]
    return got.get("price_in") and (got["price_in"], got["price_out"])


def _jobs(n, model):
    return [{"name": f"P{i}", "url": "https://example.com/x.pdf", "body": {"model": model, "messages": [], "max_tokens": 16000},
             "prov": {"pages": 40}} for i in range(n)]


def test_new_claude_models_have_a_price_an_effort_and_the_refusal_fallback():
    assert D.PRICES["claude-opus-5-6"] == (4.0, 20.0) and D.PRICES["claude-fable-5-2"] == (8.0, 40.0)
    assert DR.CACHE_READ["claude-opus-5-6"] == DR.CACHE_READ["claude-fable-5-2"] == 0.20
    for m in NEW:
        assert D.price_of(m), m
        assert D.output_config(m, "high", {})["effort"] == "high", m
        h, b = D.build_request(("url", "https://a/x.pdf"), "P", model=m)
        assert b["fallbacks"] == "default" and h["anthropic-beta"] == D.FALLBACK_BETA, m
        assert not SM.takes_sampling(m), m                     # a temperature is a 400 on them
    assert {"claude-opus-5-6", "claude-sonnet-5-6"} <= WS.NEW_TOOL_MODELS


def test_a_dollar_cap_holds_on_opus_5_6_instead_of_refusing_every_send():
    with tempfile.TemporaryDirectory() as d:
        rd = D.Reader(d, d, key=None, http=None, log=None, rules={"datasheet": {"max_cost_usd": 1.0, "model": "claude-opus-5-6"}})
        rd.cap_set = True
        with mock.patch.object(D.requests, "post", side_effect=AssertionError("nothing may be sent")):
            rd._guard_cost(_jobs(1, "claude-opus-5-6"))
            try:
                rd._guard_cost(_jobs(20, "claude-opus-5-6"))
                raise AssertionError("the cap did not stop the run")
            except D.DatasheetError as e:
                assert "no price known" not in str(e), e


def test_an_answer_that_never_fitted_the_form_is_not_read_even_when_its_text_looks_complete():
    msg = dict(TD.message(TD.GOOD), stop_reason=D.NO_FORM)
    try:
        D.parse_message(msg)
        raise AssertionError("read")
    except D.DatasheetError as e:
        assert "never fitted the form" in str(e), e
    assert D.parse_message(TD.message(TD.GOOD))                 # the same answer with a normal end is read


def test_it_is_asked_again_as_it_was_not_corrected():
    body = D.build_request(("url", "https://a/x.pdf"), "P", model="claude-opus-5-6")[1]
    assert R.feedback_body(body, dict(TD.message(TD.GOOD), stop_reason=D.NO_FORM, content=[]), ["x"]) == body
    asked = R.feedback_body(body, TD.message(TD.GOOD), ["pitch missing"])     # any other failed answer: corrected, as before
    assert len(asked["messages"]) == len(body["messages"]) + 2
    sent = []

    def send(b):
        sent.append(b)
        return dict(TD.message(TD.GOOD), stop_reason=D.NO_FORM, content=[]) if len(sent) == 1 else TD.message(TD.GOOD)

    def judge(m):
        try:
            D.parse_message(m)
            return "ok", []
        except D.DatasheetError as e:
            return "failed", [str(e)]
    got = LR.ask({"body": body, "part": "P", "package": None}, LR.info("claude-opus-5-6", None, probe=False), send, judge)
    assert len(sent) == 2 and sent[1]["messages"] == body["messages"]          # once more, never a loop
    assert D.parse_message(got) and got["ecadlib"]["feedback"]["kept"] == "retry"
    assert got["usage"]["input_tokens"] == 2 * TD.message(TD.GOOD)["usage"]["input_tokens"]   # both answers are paid for


def test_other_providers_names_and_prices_are_todays():
    assert price("gemini-4-argon") == (4.0, 20.0)               # doubled on 2026-12-01: a cap counted half
    assert price("gemini-3.8-flash") == (1.50, 7.50) and price("gpt-6.3-astra") == (8.0, 40.0)
    assert not SM.takes_sampling("gpt-6.2-sol") and SM.takes_sampling("gemini-4-carbon")
    assert PR.profile("gemini-4-carbon", "gemini")["tier"] == PR.profile("gpt-6.2-sol", "openai")["tier"] == "frontier"
    for pid, _, prov, _, models, *_ in ES.PROVIDERS:             # every model the setup offers has a price for the cap
        for m, _ in models if prov in ("anthropic", "openai", "gemini", "bedrock") else []:
            assert price(m), (pid, m)
    offered = {m for p in ES.PROVIDERS for m, _ in p[4]}
    assert not offered & {"gpt-5", "gpt-5-mini", "gemini-2.5-pro", "gemini-2.5-flash"}      # the last two: deprecated 2026-12-01
    for _, m, prov in C.SHEET:
        assert m == "local" or price(m), m

