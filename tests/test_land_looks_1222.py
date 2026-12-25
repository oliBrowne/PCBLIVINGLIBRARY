"""When the look at the maker's pad drawing is asked for, and what the price says of it (code audit 2026-12-22).
Plain functions: python3 -m tests.run_all test_land_looks_1222"""
import json
from pathlib import Path

from ecadlib import ai_cost as AC, datasheet as D, kicad_land_check as KL, librarian as L, pin_text as PT
from tests import test_datasheet_batch as TB, test_librarian as TL, test_review1206_release as RR
from tests.fixtures_lite import lite, no_scan

NOTHING = {"status": "none", "why": ["the pages show neither the maker's land nor the package's leads"]}


@lite
@no_scan
def test_a_read_approved_in_the_app_or_sent_as_a_batch_needs_the_drawing_too(tmp_path, monkeypatch):
    """fill_plan builds what a person approved the cost of; until this test it released pads no drawing was asked about."""
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "agreed", "pins": 5, "page": 3, "where": "pin table"})
    monkeypatch.setattr(L.Run, "src_datasheet", RR._now)
    monkeypatch.setattr(KL, "from_read", lambda st: bool(st.get("symbol")) and not st.get("verify"))     # (as if the pads were the read's)
    monkeypatch.setattr(L.Run, "maker_drawings", lambda self, *a: dict(NOTHING))
    for check, want in (("auto", "held"), ("off", "ready")):
        d = tmp_path / check
        d.mkdir()
        RR._lib(d, RR.LDO, sources=("standard",))
        it = D.fill_plan(d / "out" / "plan.json", RR._Reader(), rules={"datasheet": {"pad_drawing_check": check}}, log=RR.QUIET)[0]
        assert it["status"] == want, (check, it["status"], it.get("hold_reasons"))
        assert (it["librarian"].get("land_check") or {}).get("result") == (KL.HELD if want == "held" else None)


ODD = "U1,1,LDO,SOT-23-5,ZZ9900XQ,Acme,Regulator\n"              # only the BOM says that ZZ9900XQ is a SOT-23-5


def _filled(d, monkeypatch, change=None, line=ODD, listed=False):
    """A run with no read, then the read approved later. listed: the part search has the part, in that package."""
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "agreed", "pins": 5, "page": 3, "where": "pin table"})
    monkeypatch.setattr(L.Run, "src_datasheet", RR._now)
    triage = L.T.triage
    if listed:
        monkeypatch.setattr(L.T, "triage", lambda lines, *a, **k: [dict(r, src="digikey", src_mpn="ZZ9900XQ", src_package="SOT-23-5",
                                                                         src_package_from="digikey") for r in triage(lines, *a, **k)])
    d.mkdir()
    RR._lib(d, line, sources=("standard",))
    monkeypatch.setattr(L.T, "triage", triage)
    f = d / "out" / "librarian_state.json"
    state = json.loads(f.read_text(encoding="utf-8"))
    (change or (lambda st: None))(next(iter(state.values())))
    f.write_text(json.dumps(state), encoding="utf-8")
    it = D.fill_plan(d / "out" / "plan.json", RR._Reader(), rules={}, log=RR.QUIET)[0]
    assert len(set(it["hold_reasons"])) == len(it["hold_reasons"]), it["hold_reasons"]
    return it, next(iter(json.loads(f.read_text(encoding="utf-8")).values()))


@lite
@no_scan
def test_an_approved_read_does_not_skip_the_checks_a_run_ends_with(tmp_path, monkeypatch):
    it, st = _filled(tmp_path / "a", monkeypatch)
    assert it["status"] == "held" and "only this BOM says" in it["hold_reasons"][0], it["hold_reasons"]
    assert st["given"]["line"]["designator"] == "U1" and st["given"]["part"] == "ZZ9900XQ"       # (kept for the next step)
    it, _ = _filled(tmp_path / "b", monkeypatch, listed=True)
    assert it["status"] == "ready", it["hold_reasons"]               # the listing the run found still confirms it
    twice = lambda st: st.update(verify=["package: only this BOM says"], hint_fp="Package_TO_SOT_SMD:SOT-223")
    it, _ = _filled(tmp_path / "c", monkeypatch, twice)
    assert it["status"] == "held"
    it, _ = _filled(tmp_path / "d", monkeypatch, lambda st: st.pop("given"))
    assert it["status"] == "held" and "run the BOM again" in it["hold_reasons"][0], it["hold_reasons"]
    it, _ = _filled(tmp_path / "e", monkeypatch, lambda st: st.pop("given"), line=RR.LDO)
    assert it["status"] == "held"
    it = RR._lib(tmp_path / "e", RR.LDO)                             # and running it again does what the hold says
    assert it["status"] == "ready", it["hold_reasons"]


@lite
@no_scan
def test_a_kicad_footprint_whose_symbol_an_approved_read_gives_is_looked_up(tmp_path, monkeypatch):
    monkeypatch.setattr(L.Run, "maker_drawings", lambda self, *a: dict(NOTHING))
    monkeypatch.setattr(KL, "judge", lambda v, land, source="": (KL.HELD, "footprint: a lead stands off its pad"))
    kicad = lambda st: st["footprint"].update(source="kicad:Package_TO_SOT_SMD:SOT-23-5")
    it, _ = _filled(tmp_path / "a", monkeypatch, kicad, line=RR.LDO)
    assert it["status"] == "held" and it["librarian"]["land_check"]["result"] == KL.HELD, it["hold_reasons"]


CHIPS = "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,LCSC Part Number,Description,Datasheet\n" \
        "U1,1,ACM100,SOIC-8_3.9x4.9mm_P1.27mm,ACME,ACM100,,Op amp SOIC-8,\n" \
        "U3,1,DSPART1,,ACME,DSPART1,,Datasheet-only part,https://example.com/ds.pdf\n"


def _run(d, monkeypatch, look):
    """A KiCad chip first in the list, then a part to read. look(st): what the look at the chip's drawing gives."""
    order, read = [], L.Run.src_datasheet
    monkeypatch.setattr(L.Run, "src_datasheet", lambda self, st, *a: (order.append("read"), read(self, st, *a))[1])
    monkeypatch.setattr(KL, "applies", lambda st: str((st.get("footprint") or {}).get("source") or "").startswith("kicad:"))

    def drawings(self, st, *a):
        order.append("look")
        return look(st)
    monkeypatch.setattr(L.Run, "maker_drawings", drawings)
    http = TB.PdfHTTP({"https://example.com/ds.pdf": TB.PDF}, syms={
        "Lib:ACM100": TL.ksym("ACM100", [str(k) for k in range(1, 9)], "U", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")})
    items, _ = TL.run(d, http=http, bom=CHIPS, sources=["kicad", "standard", "datasheet"])
    return items, order


@lite
def test_kicads_footprints_are_looked_up_after_every_read(tmp_path, monkeypatch):
    items, order = _run(tmp_path, monkeypatch, lambda st: dict(NOTHING))
    assert order == ["read", "look"], order
    assert items["ACM100"]["librarian"]["land_check"]["result"] == KL.NOTED, items["ACM100"]["librarian"]


@lite
def test_a_run_stopped_before_the_look_does_not_count_the_part_as_done(tmp_path, monkeypatch):
    def stop(st):
        raise KeyboardInterrupt
    try:
        _run(tmp_path, monkeypatch, stop)
        raise AssertionError("not stopped")
    except KeyboardInterrupt:
        pass
    state = json.loads((tmp_path / "out" / "librarian_state.json").read_text(encoding="utf-8"))
    assert "DSPART1" in state and "ACM100" not in state, list(state)


def test_the_price_counts_the_look():
    est = {"rows": [{"part": "A", "model": "claude-opus-5-5", "input_tokens": 30000}], "usd": .3, "usd_max": .9}
    q = lambda **k: AC.quote(est, {"datasheet": {"pin_drawing_check": "off", **k}})
    both, no_look, neither = q(), q(pad_drawing_check="off"), q(pad_drawing_check="off", cross_check="off")
    assert neither["usd"] == .3 and neither["usd_max"] == .9
    assert .03 < both["usd"] - no_look["usd"] < .3 and .2 < both["usd_max"] - no_look["usd_max"] < 2
    assert "a look at the pad drawing" in both["text"] and "drawing" not in no_look["text"]
    est["rows"][0]["model"] = "claude-unpriced-9"
    assert q(cross_check="off")["usd"] is None


def _reader(d, http, key="sk-test", **k):
    return D.Reader(d / "out", d / "cache", key=key, http=http, batch=False, sleep=lambda s: None, log=lambda *a: None, **k)


def _chip(d, monkeypatch, key="sk-test", **k):
    """A run over one chip KiCad has, with no look bought. -> (items, looks asked for later, http)."""
    asked = []
    monkeypatch.setattr(D.Reader, "drawings", lambda self, job, package=None: (asked.append(job["part"]), dict(NOTHING, lands=[], outlines=[]))[1])
    url = "https://example.com/ds1.pdf"
    http = TB.PdfHTTP({url: TB.PDF}, syms={"Lib:ACM100": TL.ksym("ACM100", [str(n) for n in range(1, 9)], "U",
                                                                 "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", datasheet=url)})
    bom = "\n".join(CHIPS.splitlines()[:2]) + "\n"
    items, _ = TL.run(d, http=http, bom=bom, sources=["kicad", "standard", "datasheet"], reader=_reader(d, http, key, **k))
    return items, asked, http, bom


@lite
def test_a_look_at_a_library_part_is_priced_first_and_bought_after_the_yes(tmp_path, monkeypatch):
    """The page, Altium and KiCad ask the price first: such a part was never looked at there, and a key was said to be missing."""
    items, asked, http, _ = _chip(tmp_path, monkeypatch, estimate=True)
    why = items["ACM100"]["librarian"]["land_check"]["why"]
    assert not asked and "waits for your yes" in why and items["ACM100"]["status"] == "ready", why
    est = D.estimate_plan(tmp_path / "out" / "plan.json", _reader(tmp_path, http, estimate=True))
    q = AC.quote(est, {})
    assert q["looks"] == q["names"] == ["ACM100"] and q["parts"] == 1 and .02 < q["usd"] < .3 and q["usd_max"] < 2, q
    assert "1 finished footprint can be compared with the maker's drawing by AI" in q["text"] and "read" not in q["text"], q["text"]
    assert "1 finished footprint is compared" in D.format_estimate(est) and not asked
    assert AC.quote(est, {}, key_set=False) is None                  # no key: nobody is asked for one for a finished part
    it = D.fill_plan(tmp_path / "out" / "plan.json", _reader(tmp_path, http), rules={}, log=RR.QUIET)[0]
    assert asked == ["ACM100"] and "neither the maker's land" in it["librarian"]["land_check"]["why"], it["librarian"]["land_check"]
    assert AC.quote(D.estimate_plan(tmp_path / "out" / "plan.json", _reader(tmp_path, http, estimate=True)), {}) is None    # once


@lite
def test_a_wrong_library_part_is_held_after_the_yes(tmp_path, monkeypatch):
    _, _, http, _ = _chip(tmp_path, monkeypatch, estimate=True)
    monkeypatch.setattr(KL, "judge", lambda v, land, source="": (KL.HELD, "footprint: a lead stands off its pad"))
    it = D.fill_plan(tmp_path / "out" / "plan.json", _reader(tmp_path, http), rules={}, log=RR.QUIET)[0]
    assert it["status"] == "held" and "a lead stands off its pad" in str(it["hold_reasons"]), it["hold_reasons"]


@lite
def test_a_run_says_what_the_looks_cost_before_the_first_and_looks_when_a_key_came_later(tmp_path, monkeypatch):
    items, asked, http, bom = _chip(tmp_path, monkeypatch, key=None)
    assert not asked and "no AI key" in items["ACM100"]["librarian"]["land_check"]["why"]
    said, order = [], []
    monkeypatch.setattr(L.Run, "kicad_land_drawn", lambda self, st, *a: order.append(list(said)))
    TL.run(tmp_path, http=http, bom=bom, sources=["kicad", "standard", "datasheet"], reader=_reader(tmp_path, http), log=said.append)
    assert len(order) == 1 and any("1 finished footprint is compared" in m and "at most $" in m for m in order[0]), order


@lite
def test_a_benchmark_run_records_the_look_and_replays_it(tmp_path, monkeypatch):
    from ecadlib import pdf_render as PR
    from ecadlib.eval import runner as R
    from tests.test_drawing_check_1222 import answer, message
    pages = ["XBK4316 data sheet\nRecommended land pattern\nPackage outline\nDimensions in mm"]
    monkeypatch.setattr(PR, "render_png", lambda data, p, dpi: b"png")
    monkeypatch.setattr(D.Reader, "_page_texts", lambda self, *a: pages)
    said = dict(message(answer()), usage={"input_tokens": 10000, "output_tokens": 1000})
    sent = []
    monkeypatch.setattr(D.Reader, "pin_drawing_message", lambda self, *a: (sent.append(a[-1]), said)[1])
    job = {"data": b"%PDF", "part": "XBK4316", "name": "XBK4316", "url": "u", "where": "BOM"}
    rec = tmp_path / "rec"
    rec.mkdir()
    (rec / "XBK4316.json").write_text(json.dumps({"part": "XBK4316"}), encoding="utf-8")
    live = R.EvalReader(tmp_path / "a", tmp_path / "c", key="k", record=rec, log=None)
    assert live.drawings(job, "SOIC")["status"] == "read" and sent == ["pad_drawing"]
    kept = json.loads((rec / "XBK4316.json").read_text(encoding="utf-8"))
    assert kept["pads"]["message"] == said and "pins" not in kept
    used = dict(live.used["XBK4316"], usage={"input_tokens": 1, "output_tokens": 1})
    assert R._cost(used, "claude-opus-5-5")[0] == 10001 and "look at the pad drawing" in R._cost(used, "claude-opus-5-5")[3]
    again = R.EvalReader(tmp_path / "b", tmp_path / "c", key=None, replay=rec, log=None)
    assert again.drawings(dict(job, recording=kept), "SOIC")["lands"] and sent == ["pad_drawing"]      # nothing sent
    got = again.drawings(dict(job, recording={"pins": kept["pads"]}), "QFN")
    assert got["status"] == "none" and "no recorded look" in got["why"], got           # never the pin drawing's answer
    saved = R.EvalReader(tmp_path / "d", tmp_path / "c", key="k", cached_only=True, log=None)
    assert saved.drawings(job, "SOIC")["status"] == "none" and sent == ["pad_drawing"]


def _fails(monkeypatch, e, asked):
    def drawings(self, job, package=None):
        asked.append((job["part"], bool(job.get("data"))))
        if isinstance(e, dict):
            return e
        raise e
    monkeypatch.setattr(D.Reader, "drawings", drawings)


@lite
def test_no_answer_from_the_ai_service_says_nothing_of_the_part_and_is_asked_again(tmp_path, monkeypatch):
    """Busy, no credit, a refused key, the cost cap: a good part was held for good, or never offered again (review 2026-12-23)."""
    capped = {"status": "none", "why": "not sent: over the cap", "owed": True, "lands": [], "outlines": [], "pages": []}
    for k, e in (("busy", D.APIError("overloaded_error: Overloaded")), ("cap", capped)):
        (tmp_path / k).mkdir()
        _, _, http, bom = _chip(tmp_path / k, monkeypatch, estimate=True)
        plan, asked = tmp_path / k / "out" / "plan.json", []
        _fails(monkeypatch, e, asked)
        it = D.fill_plan(plan, _reader(tmp_path / k, http), rules={}, log=RR.QUIET)[0]
        check = it["librarian"]["land_check"]
        assert it["status"] == "ready" and check["owed"] and ("gave no answer" in check["why"] or "over the cap" in check["why"]), it
        assert AC.quote(D.estimate_plan(plan, _reader(tmp_path / k, http, estimate=True)), {})["looks"] == ["ACM100"]
        again = lambda: TL.run(tmp_path / k, http=http, bom=bom, sources=["kicad", "standard", "datasheet"], reader=_reader(tmp_path / k, http))
        items, _ = again()
        items, _ = again()
        assert len(asked) == 3 and items["ACM100"]["status"] == "ready", (k, asked)
        tried = items["ACM100"]["librarian"]["tried"]
        assert len(tried) == len(set(tried)), tried


@lite
def test_a_read_whose_look_got_no_answer_is_held_and_asked_again_with_the_same_pdf(tmp_path, monkeypatch):
    from ecadlib import drawing_check as DC
    r = L.Run(tmp_path, None, None, [], ["datasheet"], "k", rules={}, reader=_reader(tmp_path, None))
    (tmp_path / "f.kicad_mod").write_text("(footprint x)", encoding="utf-8")
    item = {"name": "X1", "parameters": [{"name": "Manufacturer Part Number", "value": "X1"}]}
    st = {"name": "X1", "symbol": {"source": "datasheet:X1"}, "footprint": {"source": "datasheet:X1", "kicad_mod": "f.kicad_mod"},
          "verify": [], "tried": [], "review": []}
    asked, there = [], [(b"%PDF 1", "u")]
    monkeypatch.setattr(L.Run, "datasheet_pdf", lambda self, *a: there[0])
    monkeypatch.setattr(DC, "pads_of", lambda text: [])
    r._read_job = {"X1": {"data": b"%PDF 1", "part": "X1", "name": "X1", "package": "QFN", "cited_pages": [3]}}
    _fails(monkeypatch, D.APIError("Overloaded"), asked)
    r.kicad_land_drawn(st, item, {}, {})
    assert st["verify"] == [st["land_check"]["why"]] and "gave no answer" in st["verify"][0] and st["land_check"]["owed"], st
    assert "data" not in st["land_check"]["look_job"] and json.dumps(st)             # kept in the state file, without the PDF
    r.kicad_land_drawn(st, item, {}, {})                                             # asked again, held once
    assert len(st["verify"]) == 1 and asked == [("X1", True)] * 2, (st, asked)
    st["verify"].append("package: only this BOM says")                               # another hold: not asked, nothing lost
    st.pop("given")
    r.kicad_land_drawn(st, item, {}, {})
    assert len(asked) == 2 and len(st["verify"]) == 2 and st["land_check"]["owed"] and st["given"]["part"] == "X1"
    st["verify"].pop()
    there[0] = (b"%PDF another", "u")                                                # not the file the read was made from
    for there[0] in (there[0], (None, None)):                                        # ... or no file at all: nothing is asked,
        r.kicad_land_drawn(st, item, {}, {})                                         # and the part still waits for its look
        assert len(asked) == 2 and st["land_check"]["owed"] and "could not be fetched again" in st["verify"][0], st
        assert len(st["verify"]) == 1 and st["land_check"]["look_job"]["sha256"]
    there[0] = (b"%PDF 1", "u")
    _fails(monkeypatch, {"status": "read", "why": "", "lands": [], "outlines": [], "pages": [3]}, asked)
    monkeypatch.setattr(DC, "verdict", lambda *a, **k: {"status": "maker", "own": True})
    r.kicad_land_drawn(st, item, {}, {})
    assert not st["verify"] and st["land_check"]["result"] == KL.FITS and "owed" not in st["land_check"], st


@lite
def test_the_looks_at_kicads_footprints_are_a_choice_of_their_own(tmp_path, monkeypatch):
    """One yes paid for the read and for 20 looks at finished parts, and nobody could buy the read alone (review 2026-12-23)."""
    est = {"rows": [{"part": "A", "model": "claude-opus-5-5", "input_tokens": 30000}], "usd": .3, "usd_max": .9, "looks": ["K1", "K2"]}
    ask = {"datasheet": {"pad_drawing_check": "reads"}}
    with_, without = AC.quote(est, {}, offer=True), AC.quote(est, ask, offer=True)
    assert with_["offer"]["on"] and with_["names"] == ["A", "K1", "K2"] and not without["offer"]["on"] and without["names"] == ["A"]
    assert "Also compare 2 library footprints" in with_["offer"]["text"] and "offer" not in AC.quote(est, {})
    assert with_["offer"]["other"]["usd"] == without["usd"] == AC.quote(est, {}, looks=False)["usd"] < with_["usd"]
    assert without["offer"]["other"]["usd"] == with_["usd"] == AC.quote(est, ask, looks=True)["usd"]
    assert "pad drawing" in without["text"]                                                # the read's own look stays with the read
    only = dict(est, rows=[])
    assert AC.quote(only, ask) is None and AC.quote(only, {}, key_set=False, offer=True) is None
    q = AC.quote(only, ask, offer=True)
    assert q["parts"] == 0 and q["usd"] == 0 and q["offer"]["other"]["parts"] == 2 and AC.quote(only, {}, offer=True)["offer"]["other"]["parts"] == 0
    off = AC.quote(est, {"datasheet": {"pad_drawing_check": "off"}}, looks=True, offer=True)
    assert "offer" not in off and off["names"] == ["A"]
    assert AC.quote(dict(only, relooks=["R"]), ask)["names"] == ["R"]                     # a read that waits for its look

    _, asked, http, bom = _chip(tmp_path, monkeypatch, estimate=True)
    plan = tmp_path / "out" / "plan.json"
    it = D.fill_plan(plan, _reader(tmp_path, http), rules={}, log=RR.QUIET, looks=False)[0]
    assert not asked and it["status"] == "ready" and it["librarian"]["land_check"]["owed"]
    it = D.fill_plan(plan, _reader(tmp_path, http), rules=ask, log=RR.QUIET)[0]
    assert not asked and it["status"] == "ready"
    assert AC.quote(D.estimate_plan(plan, _reader(tmp_path, http, estimate=True, rules=ask)), ask, looks=True)["looks"] == ["ACM100"]
    said = []
    items, _ = TL.run(tmp_path, http=http, bom=bom, sources=["kicad", "standard", "datasheet"], reader=_reader(tmp_path, http, rules=ask), rules=ask, log=said.append)
    assert not asked and "only when you ask" in items["ACM100"]["librarian"]["land_check"]["why"] and "is compared" not in str(said)
    D.fill_plan(plan, _reader(tmp_path, http), rules=ask, log=RR.QUIET, looks=True)
    assert asked == ["ACM100"]


@lite
def test_an_older_saved_look_buys_no_new_one(tmp_path, monkeypatch):
    """A look saved for another PDF, package, model or by older instructions let a new one be sent with the looks turned off
    (review 2026-12-23). Its own answer is used, free, whatever the setting."""
    from ecadlib import drawing_read as DR, pdf_render as PR
    from tests.test_drawing_check_1222 import answer, message
    real, ask = D.Reader.drawings, {"datasheet": {"pad_drawing_check": "reads"}}
    _, _, http, bom = _chip(tmp_path, monkeypatch, estimate=True)
    monkeypatch.setattr(D.Reader, "drawings", real)
    monkeypatch.setattr(DR, "pages", lambda *a, **k: [1])
    monkeypatch.setattr(PR, "render_png", lambda *a: b"png")
    monkeypatch.setattr(D.Reader, "_page_texts", lambda *a: ["land pattern"])
    sent = []
    monkeypatch.setattr(D.Reader, "_send_fn", lambda self, job: (lambda body: (sent.append(job["part"]), dict(
        message(answer()), usage={"input_tokens": 9000, "output_tokens": 900}))[1], None))
    run = lambda rules, key="sk-test": TL.run(tmp_path, http=http, bom=bom, sources=["kicad", "standard", "datasheet"], rules=rules,
                                              reader=_reader(tmp_path, http, key, rules=rules))[0]["ACM100"]["librarian"]["land_check"]
    old = {"key": "pads-" + "0" * 24, "part": "ACM100", "message": {}}
    for rec, counts in ((old, False), (dict(old, look=DR.version()), True)):
        rd = _reader(tmp_path, http)
        rd.results.put(old["key"], rec)
        assert DR.saved_look(rd, "ACM100") is counts
        assert "only when you ask" in run(ask)["why"] and "no AI key" in run({}, None)["why"] and not sent, sent
    got = run({})
    assert sent == ["ACM100"] and "owed" not in got, (sent, got)
    for f in rd.results.dir.glob("pads-0*.json"):
        f.unlink()
    st = tmp_path / "out" / "librarian_state.json"
    state = json.loads(st.read_text(encoding="utf-8"))
    state["ACM100"]["land_check"]["owed"], state["ACM100"]["given"] = True, {"line": {}, "row": {}, "part": "ACM100"}
    st.write_text(json.dumps(state), encoding="utf-8")
    assert run(ask)["why"] == got["why"] and sent == ["ACM100"]                      # the saved answer, not sent again


@lite
def test_an_approved_read_looks_for_the_sheet_in_the_folder_of_the_run(tmp_path, monkeypatch):
    """The app keeps its downloads outside the output folder: the look found no PDF there and the pads went out not compared."""
    items, asked, http, _ = _chip(tmp_path, monkeypatch, estimate=True)
    dirs, now = [], D.PdfStore.__init__
    monkeypatch.setattr(D.PdfStore, "__init__", lambda self, cache_dir, *a, **k: (dirs.append(Path(cache_dir)), now(self, cache_dir, *a, **k))[1])
    D.fill_plan(tmp_path / "out" / "plan.json", _reader(tmp_path, http), rules={}, log=RR.QUIET)
    assert asked == ["ACM100"] and set(dirs) == {tmp_path / "cache"}, dirs


@lite
@no_scan
def test_an_approved_read_is_asked_with_what_the_part_search_said(tmp_path, monkeypatch):
    """A MOSFET whose part search names another package than its sheet was held in a run and released through the app: the read
    approved there was asked with an empty part search row and a bare BOM line (stress test 2026-12-23)."""
    got = []
    monkeypatch.setattr(RR, "_now", (lambda now: lambda *a: (got.append((dict(a[3]), dict(a[4]), a[5])), now(*a))[1])(RR._now))
    it, _ = _filled(tmp_path / "b", monkeypatch, listed=True)
    ln, row, kind = got[-1]
    assert row["src_package"] == "SOT-23-5" and ln["designator"] == "U1" and ln["footprint"], (ln, row)
    item = {"name": "X", "parameters": [{"name": "Datasheet", "value": "https://new.example/x.pdf"}, {"name": "Manufacturer Part Number", "value": "X"}]}
    ln, row, mpn = D._saved_line(item, {"given": {"line": {"datasheet": "https://old.example/x.pdf", "lcsc": "C1", "footprint": "F"},
                                               "row": {"a": 1}, "part": "X"}})
    assert ln == {"datasheet": "https://new.example/x.pdf", "datasheet_from": "", "lcsc": "C1", "footprint": "F"} and row == {"a": 1} and mpn == "X"
    other = {"line": {"footprint": "F"}, "row": {"src_mpn": "OLD-PART-A"}, "part": "OLD-PART-A"}        # the plan's number was changed
    assert D._saved_line(item, {"given": other}) == D._saved_line(item, None) and D._saved_line(item, {"given": dict(other, part="x")})[1]
    it, st = _filled(tmp_path / "c", monkeypatch, lambda st: st["given"].update(part="OLD-PART-A"), listed=True)
    assert it["status"] == "held" and "with the right part number" in it["hold_reasons"][0] and got[-1][1] == {}, it["hold_reasons"]
    assert D._saved_line(item, None) == ({"datasheet": "https://new.example/x.pdf", "datasheet_from": "", "lcsc": ""}, {}, "X")      # an older plan


@lite
@no_scan
def test_an_approved_read_finds_the_pdf_it_was_made_from(tmp_path, monkeypatch):
    """The app's way looked for PDFs beside the plan, not in the reader's cache: offline the drawing check then said that no
    datasheet could be had, and the part went out as not compared (stress test 2026-12-23)."""
    seen = []
    monkeypatch.setattr(RR._Reader, "cache_dir", tmp_path / "shared")
    monkeypatch.setattr(L.Run, "finish_part", (lambda real: lambda self, *a, **k: (
        seen.append(Path(self._kicad_args[0]).parent), real(self, *a, **k))[1])(L.Run.finish_part))
    _filled(tmp_path / "a", monkeypatch, listed=True)
    assert seen[-1] == tmp_path / "shared", seen


def _no_without_a_look(tmp_path, monkeypatch, source):
    """New instructions for the look (an update), and with looks not wanted or no key the part a look had held was ready, only
    "not compared" (stress test 2026-12-23)."""
    from ecadlib import drawing_check as DC
    _, _, http, bom = _chip(tmp_path, monkeypatch, estimate=True)
    can, says, now = [True], ["differs"], L.Run.kicad_land_drawn
    monkeypatch.setattr(L.Run, "kicad_land_drawn", lambda self, st, *a: (
        st["footprint"].update(source=source + st["footprint"]["source"].partition(":")[2]), now(self, st, *a))[1])
    monkeypatch.setattr(L.Run, "maker_drawings", lambda self, *a: {"lands": []} if can[0] else dict(NOTHING, owed=True))
    monkeypatch.setattr(DC, "verdict", lambda *a, **k: {"status": says[0], "why": ["the pads are 1 mm wider"]})

    def run(refresh=()):
        return TL.run(tmp_path, http=http, bom=bom, sources=["kicad", "standard", "datasheet"], refresh=list(refresh) or None,
                      reader=_reader(tmp_path, http, "sk-test"))[0]["ACM100"]
    it = run()
    assert it["status"] == "held" and "does not fit" in it["hold_reasons"][0], it["hold_reasons"]
    assert ("KiCad's" in it["hold_reasons"][0]) == (source == "kicad:"), it["hold_reasons"]
    can[0] = False
    for _ in range(3):                                               # each time from what the last one left
        it = run(["ACM100"])
        assert it["status"] == "held" and it["hold_reasons"] == ["verify: " + it["librarian"]["land_check"]["why"]], it["hold_reasons"]
    real = L.Run.maker_drawings
    monkeypatch.setattr(L.Run, "maker_drawings", lambda self, *a: (_ for _ in ()).throw(KeyboardInterrupt()))    # stopped at the look
    try:
        run(["ACM100"])
    except KeyboardInterrupt:
        pass
    monkeypatch.setattr(L.Run, "maker_drawings", real)
    assert run(["ACM100"])["status"] == "held"
    out = tmp_path / "out"
    fill = lambda: next(i for i in D.fill_plan(out / "plan.json", _reader(tmp_path, http, "sk-test"), rules={}, log=lambda *a: None,
                                               looks=True) if i["name"] == "ACM100")
    for e in (D.AssistantPending("not answered yet"), ValueError("a check that breaks")):   # asked again, and still no answer
        monkeypatch.setattr(L.Run, "maker_drawings", lambda self, *a: (_ for _ in ()).throw(e))
        assert fill()["status"] == "held"
        monkeypatch.setattr(L.Run, "maker_drawings", real)
        assert run(["ACM100"])["status"] == "held", e
    can[0], says[0] = True, "unproven"                               # a new look that could not read the drawing
    assert run(["ACM100"])["status"] == "held" and fill()["status"] == "held" and run(["ACM100"])["status"] == "held"
    can[0] = False
    assert run(["ACM100"])["status"] == "held"
    can[0], says[0] = True, "leads"                                  # a new look may free it, in the app too
    it = fill()
    assert it["status"] == "ready", it["hold_reasons"]
    can[0], says[0] = True, "differs"
    assert run(["ACM100"])["status"] == "held"
    can[0] = False
    monkeypatch.setattr(KL, "land_print", lambda *a: "other pads")   # another footprint, or another part number
    assert run(["ACM100"])["status"] == "ready"


@lite
def test_a_pick_meets_what_an_earlier_look_said_of_the_very_same_pads(tmp_path, monkeypatch):
    """A part held for something else too keeps the look's no only as the earlier one: a symbol picked for it, which has no look
    to ask with, released the pads the look had found wrong. A person's own footprint settles it, an assistant's (held as its
    pick) leaves it for the next run."""
    from ecadlib import drawing_check as DC, resolve as RS
    symbol, land, other = "kicad:Lib:ACM100", "kicad:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "kicad:Package_SO:SO-8_3.9x4.9mm_P1.27mm"
    monkeypatch.setattr(TL, "FOOTS", dict(TL.FOOTS, **{other[6:]: TL.FOOTS[land[6:]].replace("SOIC-8_", "SO-8_").replace("(at -2.4725 ", "(at -2.7 ")}))
    (tmp_path / "first").mkdir()
    _, _, http, bom = _chip(tmp_path / "first", monkeypatch, estimate=True)
    monkeypatch.setattr(L.Run, "maker_drawings", lambda self, *a: {"lands": []})
    monkeypatch.setattr(DC, "verdict", lambda *a, **k: {"status": "differs", "why": ["the pads are 1 mm wider"]})
    n = iter(range(9))

    def pick(kind, *refs, approve=True, looked=False, pads=None):
        """looked: the no stands in the run just made, else it is an earlier one and another hold is settled since."""
        d = tmp_path / str(next(n))
        d.mkdir()
        it = TL.run(d, http=http, bom=bom, sources=["kicad", "standard", "datasheet"], reader=_reader(d, http, "sk-test"))[0]["ACM100"]
        plan, state = d / "out" / "plan.json", d / "out" / "librarian_state.json"
        st = json.loads(state.read_text(encoding="utf-8"))["ACM100"]
        assert it["status"] == "held" and len(it["hold_reasons"]) == 1 and st["land_check"]["why"] in it["hold_reasons"][0], it
        if not looked:
            no = st.pop("land_check")
            st.update(verify=[], land_before={"land": pads or no["land"], "why": no["why"]})
            state.write_text(json.dumps({"ACM100": st}), encoding="utf-8")
            items = json.loads(plan.read_text(encoding="utf-8"))
            items[0]["librarian"].pop("land_check")
            plan.write_text(json.dumps([dict(items[0], verify=[])]), encoding="utf-8")
        for ref in refs:
            got = RS.choose(plan, "ACM100", kind, ref, src=RS.Sources(http=http), approve=approve, user="pat" if approve else None)
        kept = KL.earlier_no(json.loads(state.read_text(encoding="utf-8"))["ACM100"])
        return got["status"], any("the pads are 1 mm wider" in h for h in got["hold_reasons"]), bool(kept)
    for looked in (False, True):
        assert pick("symbol", symbol, looked=looked) == ("held", True, True), looked
        assert pick("footprint", land, looked=looked) == ("ready", False, False), looked
        assert pick("footprint", other, approve=False, looked=looked) == ("held", False, True), looked
    assert pick("symbol", symbol, pads="other pads") == ("ready", False, True)    # another footprint, or another part number


@lite
def test_a_footprint_a_look_found_wrong_stays_held_when_no_look_can_be_had(tmp_path, monkeypatch):
    _no_without_a_look(tmp_path, monkeypatch, "kicad:")


@lite
def test_a_standard_footprint_a_look_found_wrong_stays_held_too(tmp_path, monkeypatch):
    _no_without_a_look(tmp_path, monkeypatch, "standard:")


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_land_looks_1222"]))
