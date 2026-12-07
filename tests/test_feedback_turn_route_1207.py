"""The one feedback turn of a read (feedback_retry) went only where the route would stop on a FAILED answer: a wider
page level or a stronger model comes first. An answer the route itself judges ok, or incomplete at its last step,
stops the route all the same, so what the feedback turn alone asks for was never asked (12-07 benchmark run):
BCV61's land (Nexperia p10, written into its notes only, other_json "x") at 6 of 13 pages, and C3D08060G's empty
other_json at the last step. Now the turn goes wherever the route stops on the answer, by the route's own verdict;
and an answer whose other_json came back empty is asked once for it (it may list what the pages do not print)."""
import copy, json, tempfile

from ecadlib import datasheet as D
from tests import test_bench_nofp_1023 as BN, test_crosscheck as TC, test_datasheet_batch as TB, \
    test_holds_misses_1022 as HM, test_ds_route as TR

FILLER = [["Electrical characteristics", f"Table {i}", "VIN 2.7 V to 5.5 V", "IQ 35 uA"] for i in range(8)]


def _runs(answers, pages=None, budget=3):
    """read_through_librarian on a PDF longer than the page budget (a wider level is left on the route), the reads
    answered in turn."""
    sent = []

    def by(kind, model, body):
        if "Part: DSPART1" not in json.dumps(body["messages"][0]):
            return TR.on_page(BN.TD_complete(copy.deepcopy(answers[0])))
        sent.append(body)
        return TR.on_page(BN.TD_complete(copy.deepcopy(answers[min(len(sent), len(answers)) - 1])))
    pdf = TR.pdf_lines(pages or [["TESTPART 3 A buck converter", "VQFN-16 3x3 mm"], HM.POINTER, HM.LAND_PAGE] + FILLER)
    with tempfile.TemporaryDirectory() as d:
        http = TB.PdfHTTP({"https://example.com/ds.pdf": pdf, "https://www.lcsc.com/datasheet/C9999.pdf": pdf})
        rules = TR.no_cross_check({"datasheet": {"page_budget": budget}})
        items, _, _ = TB.run2(d, TC.API(by), http=http, reader_kw={"batch": False, "rules": rules})
        return items["DSPART1"], sent


def test_an_answer_the_route_keeps_gets_the_land_turn_even_with_wider_pages_left():
    a, sent = _runs([HM.odd_ep(), BN._with_land(HM.odd_ep())])
    assert len(sent) == 2, [len(json.dumps(s)) for s in sent]
    fb = json.dumps(sent[1]["messages"][-1]["content"])
    assert "land" in fb and "pad_length" in fb, fb
    assert (a.get("footprint") or {}).get("file"), a["librarian"]["tried"]


def test_an_answer_with_its_land_gets_no_turn():
    _, sent = _runs([BN._with_land(HM.odd_ep())])
    assert len(sent) == 1, len(sent)


def test_an_empty_other_json_is_named_in_the_turn():
    assert D.empty_other_json({"content": [{"type": "text", "text": json.dumps({"package": {"other_json": "x"}})}]})
    assert D.empty_other_json({"content": [{"type": "text", "text": json.dumps({"package": {"other_json": "{}"}})}]})
    assert not D.empty_other_json({"content": [{"type": "text", "text": json.dumps(
        {"package": {"other_json": json.dumps({"pin_count": 4})}})}]})
    assert not D.empty_other_json({"content": [{"type": "text", "text": json.dumps({"package": {"name": "SOT-23"}})}]})
    assert not D.empty_other_json({"content": [{"type": "text", "text": "not json"}]})
    assert D.OTHER_JSON_EMPTY.startswith("other_json:") and "unresolved" in D.OTHER_JSON_EMPTY


def test_only_an_incomplete_answer_is_asked_for_its_empty_other_json():
    msg = {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps({"package": {"other_json": "x"}})}]}
    with tempfile.TemporaryDirectory() as d:
        rd = TR.reader(d, {})
        rd._judge = lambda job, rec: ("incomplete", ["pin_count missing"], {"spec": {}})
        assert rd._verdict({}, msg) == ("failed", [D.OTHER_JSON_EMPTY, "pin_count missing"])
        rd._judge = lambda job, rec: ("ok", [], {"spec": {}})              # a part built right from it stays so
        rd._land_left_out = lambda job, res: []
        assert rd._verdict({}, msg) == ("ok", [])
        rd._judge = lambda job, rec: ("failed", ["schema: x"], None)       # the route's own failure: named too
        assert rd._verdict({}, msg) == ("failed", [D.OTHER_JSON_EMPTY, "schema: x"])
