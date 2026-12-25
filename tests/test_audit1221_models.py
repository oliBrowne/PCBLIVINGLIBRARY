"""Models of December 2026: Claude Opus 5.6 / Fable 5.2 priced and set up like their siblings, the stop reason
"schema_enforcement_failed" (an answer that never fitted the form), and the other providers' current names and prices."""
import copy, json, tempfile
from unittest import mock

from ecadlib import (costs as C, crosscheck as CC, datasheet as D, ds_route as DR, ds_search as WS, easy_setup as ES,
                     house_style as HS, pin_drawing as PD, visual_check as VC)
from ecadlib.llm import profiles as PR, rails as R, run as LR, sampling as SM

from tests import (test_crosscheck as TC, test_datasheet as TD, test_datasheet_batch as TB, test_ds_route as TR,
                   test_visual_check as TV)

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
        h, b = D.build_request(("url", "https://a.example/x.pdf"), "P", model=m)
        assert b["fallbacks"] == "default" and h["anthropic-beta"] == D.FALLBACK_BETA, m
        assert not SM.takes_sampling(m), m                     # a temperature is a 400 on them
    assert set(NEW) <= WS.NEW_TOOL_MODELS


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
    body = D.build_request(("url", "https://a.example/x.pdf"), "P", model="claude-opus-5-6")[1]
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


def never_fitted(ext):
    """An answer whose text looks whole, under the stop reason that says it never fitted the form."""
    return dict(TD.message(ext, model="claude-opus-5-6"), stop_reason=D.NO_FORM)


class Api(TB.FakeAPI):
    """The next answer of `reads` / `checks` for each request (the last one again when they run out)."""

    def __init__(self, reads, checks=()):
        super().__init__()
        self.reads, self.checks, self.sent = list(reads), list(checks), []

    def post(self, url, headers=None, json=None, timeout=None):
        if not url.endswith("/v1/messages"):
            return super().post(url, headers, json, timeout)
        q = self.checks if json["system"][0]["text"].startswith("You check the package") else self.reads
        self.sent.append(json)
        a = q.pop(0) if len(q) > 1 else q[0]
        return TB.R(*a) if isinstance(a, tuple) else TB.R(200, copy.deepcopy(a))


RULES = {"datasheet": {"model": "claude-opus-5-6", "web_search": False, "archive": False, "pin_drawing_check": "off"}}


def rules(**ds):
    return {"datasheet": {**RULES["datasheet"], **ds}}


def test_no_reader_takes_an_answer_that_never_fitted_the_form():
    """Each of these passes with a normal end. With this stop reason the text can be cut short anywhere, and a field that
    is missing (a warning found in the PDF, a doubt noted) reads as "nothing to report"."""
    drawing = {"pinout_found": True, "package_title": "SOT23", "view": "top", "numbers_printed": False, "connections": [],
               "terminals": [{"number": "", "label": "D", "side": "top", "position": 1}], "notes": "", "embedded_instructions": []}
    for parse, ext, refused in ((CC.parse, TC.check_answer(), CC.Unavailable), (PD.parse, drawing, PD.Unavailable)):
        assert parse(TD.message(ext))
        try:
            parse(never_fitted(ext))
            raise AssertionError(f"{parse.__module__} read it")
        except refused:
            pass
    good = TV.message(TV.answer())
    assert VC.parse_verdict(good, VC.REQUIRED["footprint"])[0] == "pass"
    assert VC.parse_verdict(dict(good, stop_reason=D.NO_FORM), VC.REQUIRED["footprint"])[0] == "doubt"
    form = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"], "additionalProperties": False}
    assert HS._parse(TD.message({"a": 1}), form)[0] == {"a": 1} and HS._parse(never_fitted({"a": 1}), form)[0] is None
    assert [R.unread(m) for m in ({"stop_reason": "end_turn"}, {}, None, {"stop_reason": "refusal"})] == ["", "", "", "refusal"]


def test_a_second_read_that_never_fitted_the_form_is_no_agreement_and_is_asked_again_next_run():
    api = Api([TD.message(TC.first(), model="claude-opus-5-6")], [never_fitted(TC.check_answer()), TD.message(TC.check_answer())])
    with tempfile.TemporaryDirectory() as d:
        first = TC.read(d, api, rules())["sidecar"]["cross_check"]
        assert first["status"] == "unchecked", first
        again = TC.read(d, api, rules())["sidecar"]["cross_check"]              # not kept in the cache as the answer
        assert again["status"] == "agreed" and len(api.sent) == 3, (again, len(api.sent))


def test_the_answer_to_the_second_request_is_kept_even_when_it_fails_more_checks():
    bad = copy.deepcopy(TD.GOOD)                                  # readable, and wrong in two ways: worth keeping (paid for)
    bad["package"].update(body_length=TD.dim("D", 4.9, 5.0, 5.1), body_width=TD.dim("E", 4.9, 5.0, 5.1),
                          pitch=TD.dim("e", None, 0.8, None))
    bad = TD.message(TR.on_page(bad), model="claude-opus-5-6")
    api = Api([never_fitted(TD.GOOD), bad])
    with tempfile.TemporaryDirectory() as d:
        res = TC.read(d, api, rules(cross_check="off"))
        assert len(api.sent) == 2 and DR.assess(res)[0] == "failed", DR.assess(res)
        TC.read(d, api, rules(cross_check="off"))
        assert len(api.sent) == 2                                                # and never bought again


def test_the_same_pages_are_asked_again_before_the_whole_pdf():
    lines = [["TESTPART buck converter", "VQFN-16 3x3 mm"], ["Pin functions", "VQFN-16", "1 SW"],
             ["Mechanical data", "VQFN-16 package outline 3x3"]] + [["Electrical characteristics", f"Table {i}"] for i in range(17)]
    api = Api([never_fitted(TD.GOOD), TD.message(TR.on_page(TD.GOOD), model="claude-opus-5-6")])
    with tempfile.TemporaryDirectory() as d, mock.patch.object(TC, "pdf3", lambda pdf=TR.pdf_lines(lines): pdf):
        TC.read(d, api, rules(cross_check="off"), package="VQFN-16-1EP_3x3mm_P0.5mm_EP1.45x1.45mm")
    assert len(api.sent) == 2 and api.sent[0]["messages"] == api.sent[1]["messages"]


def test_a_dollar_cap_counts_the_first_answer_when_the_second_request_fails():
    down = (400, {"type": "error", "error": {"type": "invalid_request_error", "message": "no"}})
    one = DR.usage_usd("claude-opus-5-6", TD.message({})["usage"])
    with tempfile.TemporaryDirectory() as d:
        api = Api([never_fitted(TD.GOOD), down])
        with TB.patched(api):
            rd = TC.reader(d, rules(cross_check="off", max_cost_usd=50.0))
            try:
                rd.read_now(rd.job("TESTPART", [(TC.URL, "BOM")], TC.QFN))
                raise AssertionError("the second request failed")
            except D.APIError:
                pass
        assert abs(rd.committed_usd - one) < 1e-6 and not rd._holds, (rd.committed_usd, rd._holds)
        (line,) = TR.ledger(d)
        assert abs(line["usd"] - one) < 1e-6 and line["verdict"] == "error", line


def test_a_house_style_question_is_asked_again_as_it_was():
    sent, form = [], {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"], "additionalProperties": False}

    def send(b):
        sent.append(copy.deepcopy(b))
        return dict(never_fitted({"a": 1}), content=[]) if len(sent) == 1 else TD.message({"a": 2})
    val, _ = HS.ask({"ai": {"model": "claude-opus-5-6"}}, "s", "u", form, send=send)
    assert val == {"a": 2} and sent[0] == sent[1]


def test_the_page_and_the_workbook_name_the_same_price_date():
    import openpyxl
    rows = C.sheet()
    assert f"checked on {C.CHECKED}" in C.doc(rows)
    with tempfile.TemporaryDirectory() as d:
        C.write_xlsx(rows, f"{d}/c.xlsx")
        notes = [r[0].value for r in openpyxl.load_workbook(f"{d}/c.xlsx")["How it is estimated"].iter_rows()]
    assert any(C.CHECKED in str(n) for n in notes), notes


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

