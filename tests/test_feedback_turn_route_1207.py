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


# ---------------------------------------------------------------- which answer is kept (review 12-07, I1)
def _ep(length, width):
    from tests import test_datasheet as TD
    e = HM.odd_ep()
    e["package"]["exposed_pad"] = {"length": TD.dim("D2", None, length, None, page=32),
                                   "width": TD.dim("E2", None, width, None, page=32)}
    return e


def _ledger(answers, pages=None, budget=3):
    from pathlib import Path
    from ecadlib import ds_route as DR
    sent = []

    def by(kind, model, body):                        # (the other parts of the run: a plain answer)
        if "Part: DSPART1" not in json.dumps(body["messages"][0]):
            return TR.on_page(BN.TD_complete(HM.odd_ep()))
        sent.append(body)
        return answers[min(len(sent), len(answers)) - 1]
    pdf = TR.pdf_lines(pages or [["TESTPART 3 A buck converter", "VQFN-16 3x3 mm"], HM.POINTER, HM.LAND_PAGE] + FILLER)
    with tempfile.TemporaryDirectory() as d:
        http = TB.PdfHTTP({"https://example.com/ds.pdf": pdf, "https://www.lcsc.com/datasheet/C9999.pdf": pdf})
        rules = TR.no_cross_check({"datasheet": {"page_budget": budget}})
        items, _, _ = TB.run2(d, TC.API(by), http=http, reader_kw={"batch": False, "rules": rules})
        led = [r for r in DR.read_ledger(Path(d) / "out" / "datasheet" / "cost.jsonl") if "DSPART1" in json.dumps(r)]
        return items["DSPART1"], sent, led


def test_a_retry_the_route_rates_worse_never_replaces_the_answer_it_kept():
    # the first answer passes the route's checks (its land only in the notes); the land turn's answer reads the wrong
    # exposed pad: the first stays, and the route stops on it as it would have (no wider pages bought)
    ok = TR.on_page(BN.TD_complete(HM.odd_ep()))
    worse = TR.on_page(BN.TD_complete(_ep(2.3, 1.2)))
    a, sent, led = _ledger([ok, worse, ok, ok])
    assert len(sent) == 2, len(sent)
    assert [r.get("verdict") for r in led] == ["ok"], led
    assert not any("2.3x1.2" in t for t in a["librarian"]["tried"]), a["librarian"]["tried"]


def test_an_answer_that_lists_what_is_missing_is_not_asked_for_its_empty_other_json():
    from tests import test_datasheet as TD
    _, _, other = D._wire_parts()

    def wire(ext, unresolved):
        e = TR.on_page(BN.TD_complete(copy.deepcopy(ext)))
        for k in other:
            e["package"][k] = None
        e["package"]["unresolved"] = unresolved
        return D.to_wire(e)
    listed = wire(TD.GOOD, ["terminal_length max (not printed)"])
    assert not D.empty_other_json({"content": [{"type": "text", "text": json.dumps(listed)}]})
    assert D.empty_other_json({"content": [{"type": "text", "text": json.dumps(wire(TD.GOOD, []))}]})
    pdf = [["TESTPART 3 A buck converter", "VQFN-16 3x3 mm"], ["Pin functions", "VQFN-16"]]
    a, sent, _ = _ledger([listed, TR.on_page(BN.TD_complete(_ep(2.3, 1.2)))], pages=pdf, budget=6)
    assert len(sent) == 1, len(sent)
    assert (a.get("footprint") or {}).get("file"), a["librarian"]["tried"]


def test_the_retry_is_ranked_by_the_routes_verdict_then_the_feedback_turns():
    with tempfile.TemporaryDirectory() as d:
        rd = TR.reader(d, {})
        verdicts = {"A": ("ok", [], {"spec": {}}), "B": ("failed", ["self-check: pad"], {"spec": {}}),
                    "C": ("ok", [], {"spec": {}}), "D": ("incomplete", ["pin_count missing"], {"spec": {}})}
        rd._judge = lambda job, rec: verdicts[rec["message"]["id"]]
        job = {"model": "m"}                          # no route: nothing to go on to
        prefer = rd._prefer(job, 1)
        msg = lambda k: {"id": k, "stop_reason": "end_turn"}
        land = ("failed", ["land pattern: page 3 prints the maker's land"])
        assert prefer(msg("A"), msg("B"), land, ("failed", ["self-check: pad"])) is False    # the route: worse
        assert prefer(msg("A"), msg("C"), land, ("ok", [])) is True                          # equal; the turn: better
        assert prefer(msg("A"), msg("C"), land, land) is True                                # equal both ways: the retry
        assert prefer(msg("D"), msg("C"), ("failed", ["x"]), ("ok", [])) is True             # the route: better
        assert prefer(msg("A"), msg("D"), land, ("incomplete", ["pin_count missing"])) is False
        refused = {"id": "C", "stop_reason": "refusal"}
        assert prefer(msg("A"), refused, land, ("refused", ["model declined"])) is False


def test_a_retry_the_route_ranks_below_an_earlier_answer_is_not_kept():
    # review 12-07, second round: the route keeps its best answer by kind, then by fewer gaps (_walk). A retry that
    # lists more unresolved than an earlier step's answer would send the route back to that answer, where it kept
    # this step's first one
    with tempfile.TemporaryDirectory() as d:
        rd = TR.reader(d, {})
        verdicts = {"A1": ("incomplete", ["pin_count missing"], {"spec": {"unresolved": []}}),
                    "R": ("incomplete", ["pin_count missing"], {"spec": {"unresolved": ["land", "tab", "pin_sides"]}}),
                    "R2": ("incomplete", ["pin_count missing"], {"spec": {"unresolved": ["land"]}})}
        rd._judge = lambda job, rec: verdicts[rec["message"]["id"]]
        msg = lambda k: {"id": k, "stop_reason": "end_turn"}
        fb1, fb2 = ("failed", [D.OTHER_JSON_EMPTY, "pin_count missing"]), ("incomplete", ["pin_count missing"])
        assert rd._answer_rank(*verdicts["R"]) == (1, -4)
        job = {"model": "m", "route": {"best": [[1, -3], 0, 0, 1]}}     # an earlier step's answer ranks (1, -3)
        prefer = rd._prefer(job, 2)
        assert prefer(msg("A1"), msg("R"), fb1, fb2) is False
        assert prefer(msg("A1"), msg("R2"), fb1, fb2) is True
        assert rd._prefer({"model": "m", "route": {}}, 1)(msg("A1"), msg("R"), fb1, fb2) is True   # nothing earlier


def test_filler_in_unresolved_still_counts_as_nothing_listed():
    def m(pkg):
        return {"content": [{"type": "text", "text": json.dumps({"package": pkg})}]}
    for filler in (["none"], ["x"], [""], ["N/A"], "none", None, []):
        assert D.empty_other_json(m({"other_json": "x", "unresolved": filler})), filler
    assert not D.empty_other_json(m({"other_json": "x", "unresolved": ["terminal_length max (not printed)"]}))
