"""EasyEDA's land is checked against the leads the datasheet's own read lists, when that read is not built (110-part
stand-in 2026-12-08: FDMT800100DC's read lists pins 1-9, the bottom drain pad being 9 after the leads; its cross-check
disagreed, so EasyEDA, asked last, built its land, which numbers the drain pad 8 and has no pad 9: built wrong). With
no standard land to hold EasyEDA's land against, a lead the read lists with no pad on it is another numbering than the
datasheet's: neither EasyEDA's footprint nor its symbol is used. The pins are the read's own, before same-net pins are
joined into one symbol pin (FDMT800100DC's symbol has one pin 5 for 5-9, which hid pad 9 from a first version).
Run:  python -m tests.test_easyeda_read_pins_1208"""
import json
import tempfile
from pathlib import Path
from unittest import mock

from ecadlib import crosscheck as CC, datasheet as D, easyeda_check as EK, easyeda_convert as EC, librarian as L
from tests import test_crosscheck as TC
from tests import test_easyeda_last as T
from tests import test_librarian as TL
from tests.fixtures_lite import lite

LINE = "U1,1,TPS1234DSGR,,ACME,TPS1234DSGR,C3003,Test regulator,"     # no footprint named: EasyEDA's land is the one
NINE = [str(i) for i in range(1, 10)]


def _soic8():
    pkg = json.loads(TL.SOIC8.read_text(encoding="utf-8"))["result"]["packageDetail"]
    return EC.footprint_to_kicad(pkg["dataStr"], pkg["title"], [])


def _held(pins):
    """A datasheet read held by its cross-check, as datasheet.Reader raises it, listing these pins."""
    def read(self, st, *a):
        e = CC.held({"status": "disagreed", "checks": [], "fields": {}})
        e.read_pins = pins
        self.cross_check_held(st, e)
    return read


def _run(read, line=LINE, http=None):
    with mock.patch.object(L.Run, "easyeda_model", lambda self, st, data, lcsc: None):   # (no 3D download)
        return T._run(line, ["standard", "datasheet", "easyeda"], http=http, datasheet=read)[0]


def _res(pins, tab=None, symbol=None):
    """A read's result as datasheet.process gives it: the sidecar's pins as read, the symbol's after joining."""
    spec = {"tab": {"number": tab}} if tab else {}
    side = [{"num": n, "name": nm} for n, nm in pins]
    return {"spec": spec, "sidecar": {"pins": side},
            "symbol": {"pins": [{"num": n, "name": nm} for n, nm in (symbol or pins)]}}


def test_a_lead_the_read_lists_with_no_pad_refuses_the_land():
    text = _soic8()
    assert EK.read_pins_problem(text, [str(i) for i in range(1, 9)]) is None
    assert EK.read_pins_problem(text, NINE) == "no pad 9, a lead the datasheet's read lists"
    assert EK.read_pins_problem(text, ["1", "2", "A1", "B12"]) == "no pads A1, B12, leads the datasheet's read lists"
    many = EK.read_pins_problem(text, [str(i) for i in range(1, 21)])
    assert many == "no pads 9, 10, 11, 12, 13, 14 and 6 more, leads the datasheet's read lists", many
    assert EK.read_pins_problem(text, []) is None and EK.read_pins_problem(text, None) is None


def test_the_pins_are_the_reads_own_before_they_are_joined():
    # FDMT800100DC: the symbol joins the drain leads 5-8 and the pad 9 into one pin 5; the read lists all nine
    fdmt = [("1", "G"), ("2", "S"), ("3", "S"), ("4", "S")] + [(str(i), "D") for i in range(5, 10)]
    assert D.read_pin_numbers(_res(fdmt, symbol=fdmt[:5])) == NINE
    # each once; no number, a removed lead's place, and pads that are no lead's are left out
    pins = [("1", "A"), (2, "B"), (" 3 ", "C"), ("3", "C"), (None, "X"), ("", "Y"), ("4", "Missing"), ("5", "removed"),
            ("6", "NC"), ("EP", "GND"), ("EP1", "GND"), ("MP1", "SHIELD"), ("SH", "S"), ("TP1", "T"), ("PAD", "GND"),
            ("7", "Pin removed"), ("8", "(no pin)"), ("9", "NP"), ("10", "-"), ("11", "N/A"), ("12", "SHIELD"),
            ("13", "Mounting"), ("14", "")]
    assert D.read_pin_numbers(_res(pins)) == ["1", "2", "3", "6", "14"]
    # a tab's number: KiCad numbers a SOT-223 / TO-252 tab with a lead's, the read after the leads
    assert D.read_pin_numbers(_res([("1", "A"), ("2", "B"), ("3", "C"), ("4", "B")], tab="4")) == ["1", "2", "3"]
    # balls: H is a row in a grid (A1, H1, J2), a mounting hole otherwise
    assert D.read_pin_numbers(_res([("A1", "x"), ("H1", "y"), ("J2", "z")])) == ["A1", "H1", "J2"]
    assert D.read_pin_numbers(_res([("1", "x"), ("H1", "hole")])) == ["1"]
    # no sidecar pins (an older result): the symbol's
    assert D.read_pin_numbers({"symbol": {"pins": [{"num": "1"}, {"num": "2"}]}}) == ["1", "2"]
    for odd in ({}, None, [], "x", {"symbol": None}, {"symbol": [1, 2]}, {"symbol": {"pins": 5}},
                {"sidecar": {"pins": "1-9"}}, {"sidecar": None, "spec": None}, {"sidecar": {"pins": [None, 3, "x"]}},
                {"spec": {"tab": "4"}, "sidecar": {"pins": [{"num": "1"}]}}):
        assert isinstance(D.read_pin_numbers(odd), list), odd


def test_the_reader_raises_its_hold_with_the_reads_pins():
    # datasheet.Reader: a cross-check that disagrees raises CC.Held carrying the read's own pins (TC's 16-pin VQFN
    # with its pad 17, a pitch the second read gives otherwise)
    api = TC.API(lambda k, m, b: TC.first() if k == "read" else TC.check_answer(pitch=0.65))
    with tempfile.TemporaryDirectory() as d:
        try:
            TC.read(d, api)
            raise AssertionError("a pitch disagreement was accepted")
        except CC.Held as e:
            assert e.read_pins == [str(i) for i in range(1, 18)], e.read_pins


def test_easyeda_is_not_built_when_the_held_read_lists_a_lead_it_has_no_pad_for():
    it = _run(_held(NINE))                                  # FDMT800100DC's shape: 8 leads and the drain pad 9
    assert it["source"]["footprint"] is None and it["source"]["symbol"] is None, it["source"]
    assert it["status"] == "held"
    assert any("not used, nor its symbol: it has no pad 9, a lead the datasheet's read lists" in t
               for t in it["librarian"]["tried"]), it["librarian"]["tried"]


def test_easyeda_still_builds_when_its_pads_cover_the_reads_leads():
    for pins in ([str(i) for i in range(1, 9)], []):
        it = _run(_held(pins))
        assert it["source"]["footprint"] == "easyeda:C3003" and it["source"]["symbol"] == "easyeda:C3003", (pins, it)
        assert it["status"] == "held"                      # (every EasyEDA conversion waits for a person's look)
    it = _run(None)                                         # no read at all: as before
    assert it["source"]["footprint"] == "easyeda:C3003", it["source"]


def test_a_tab_the_read_numbers_after_the_leads_does_not_refuse_a_tabpin_land():
    # an SOT-223 regulator: EasyEDA's land is the standard SOT-223-3_TabPin2 land (the tab numbered 2, as KiCad and
    # the benchmark number it); a held read that numbers the tab 4, after the leads, lists leads 1-3 only
    pins = D.read_pin_numbers(_res([("1", "GND"), ("2", "VOUT"), ("3", "VIN"), ("4", "VOUT")], tab="4"))
    assert pins == ["1", "2", "3"], pins
    http = TL.FakeHTTP({"C6186": TL.ee_land("AMS1117-3.3", "C6186", "SOT-223-3_TabPin2")})
    it = _run(_held(pins), line="U1,1,AMS1117-3.3,,ACME,AMS1117-3.3,C6186,LDO regulator 3.3V,", http=http)
    assert it["source"]["footprint"] in ("easyeda:C6186", "standard:SOT-223-3_TabPin2"), it["source"]
    assert not any("datasheet's read lists" in t for t in it["librarian"]["tried"]), it["librarian"]["tried"]
    # a read that numbers the tab with a lead's number keeps that lead (BTS6143D's TO-252-5: tab 3)
    assert D.read_pin_numbers(_res([(str(i), "x") for i in range(1, 6)] + [("3", "tab")], tab="3")) == \
        ["1", "2", "3", "4", "5"]


def test_easyedas_own_package_label_does_not_vouch_but_the_boms_footprint_does():
    # an SO-8 with a thermal pad: the held read lists 1-9; EasyEDA's land is a plain SOIC-8 that its own label names
    # (the standard table reads that label as SOIC-8): refused. The same land under a BOM that names SOIC-8 itself
    # (no standard source asked: the BOM's footprint is a standard land of its own) is judged against that land.
    it = _run(_held(NINE))
    assert it["source"]["footprint"] is None, it["source"]
    with mock.patch.object(L.Run, "easyeda_model", lambda self, st, data, lcsc: None):
        it = T._run(T.IC, ["datasheet", "easyeda"], datasheet=_held(NINE))[0]
    assert it["source"]["footprint"] in ("easyeda:C3003", "standard:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"), it["source"]
    assert not any("datasheet's read lists" in t for t in it["librarian"]["tried"]), it["librarian"]["tried"]


def test_leads_joined_to_the_pad_may_be_one_pad_with_the_lowest_number():
    # a MOSFET whose drain leads 5-8 are one piece of metal with the drain pad (the read joins them: joined_pins):
    # KiCad's TDSON-8-1 numbers that pad 5 alone; FDMT800100DC's EasyEDA land has 5-8 apart and no 9: refused
    def land(nums):
        return "(footprint \"X\" " + " ".join(f'(pad "{n}" smd rect (at {i} 0) (size 0.5 0.5) (layers "F.Cu"))'
                                              for i, n in enumerate(nums)) + ")"
    group = [["5", "6", "7", "8", "9"]]
    assert EK.read_pins_problem(land(["1", "2", "3", "4", "5"]), NINE, group) is None
    assert EK.read_pins_problem(land([str(i) for i in range(1, 10)]), NINE, group) is None
    assert EK.read_pins_problem(land([str(i) for i in range(1, 9)] + ["8"]), NINE, group) == \
        "no pad 9, a lead the datasheet's read lists"
    assert EK.read_pins_problem(land(["1", "2", "3", "4", "5"]), NINE) == \
        "no pads 6, 7, 8, 9, leads the datasheet's read lists"


def test_the_reads_pins_are_not_kept_in_the_saved_state():
    # the list is for EasyEDA's land, asked in the same run; a 484-ball read must not bloat librarian_state.json
    seen = {}

    def read(self, st, *a):
        _held(NINE)(self, st, *a)
        seen["pins"] = list(self.read_pins_of(st)[0])
    with tempfile.TemporaryDirectory() as d, \
            mock.patch.object(L.Run, "src_datasheet", read), \
            mock.patch.object(L.Run, "easyeda_model", lambda self, st, data, lcsc: None):
        TL.run(d, T._http(), bom=T.HEAD + "\n" + LINE + "\n", sources=["standard", "datasheet", "easyeda"])
        state = (Path(d) / "out" / "librarian_state.json").read_text(encoding="utf-8")
    assert seen["pins"] == NINE, seen
    assert "read_pins" not in state and '"9"' not in state.split('"tried"')[0], state[:500]


@lite
def test_put_datasheet_notes_the_pins_for_the_run_only(tmp_path, monkeypatch):
    # put_datasheet notes the read's pins before any check can hold it: a read held after (a failed check) leaves
    # them for EasyEDA's land, asked next; nothing goes into the part's state (ecadlib datasheet batch PLAN saves it)
    run = object.__new__(L.Run)
    run.out = tmp_path
    st = {"review": [], "tried": [], "verify": [], "name": "U1"}
    fdmt = [("1", "G")] + [(str(i), "D") for i in range(2, 10)]
    try:
        L.Run.put_datasheet(run, st, dict(_res(fdmt), needs_review=None), {"url": "", "where": "", "name": "U1",
                                                                          "part": "U1"}, "fp", "sym")
    except (KeyError, TypeError):                     # (a minimal result: it stops after the pins are noted)
        pass
    assert run.read_pins_of(st) == (NINE, []) and "read_pins" not in st, (run.__dict__, st)


class _BatchReader:
    """A datasheet reader in batch mode: flush() gives each queued job's answer."""
    assistant, offline, key, estimate_only = None, False, "k", False

    def __init__(self, answer, batch=False, defer=False):
        self.answer, self.batch, self.defer_easyeda = answer, batch, defer

    def flush(self):
        return {"J1": self.answer}

    def answered(self, job, e=None):
        return True


def _queue(self, st, item, ln, row, kind, mpn, fp_name, sym_name):
    """What src_datasheet does in batch mode: the job is queued, the part waits for the batch."""
    self.waiting.append((st, {"key": "J1", "url": "u", "where": "w", "part": "U1", "name": "U1"}, fp_name, sym_name))
    st["tried"].append("datasheet: queued for the batch (u)")


def _batch(answer, batch=False, defer=False):
    calls = []
    real = L.Run.src_easyeda

    def spy(self, st, *a, **kw):
        calls.append(st["name"])
        return real(self, st, *a, **kw)
    with tempfile.TemporaryDirectory() as d, \
            mock.patch.object(L.Run, "src_datasheet", _queue), mock.patch.object(L.Run, "src_easyeda", spy), \
            mock.patch.object(L.Run, "easyeda_model", lambda self, st, data, lcsc: None):
        items, _ = TL.run(d, T._http(), bom=T.HEAD + "\n" + LINE + "\n", sources=["standard", "datasheet", "easyeda"],
                          reader=_BatchReader(answer, batch, defer))
        state = (Path(d) / "out" / "librarian_state.json").read_text(encoding="utf-8")
    return next(iter(items.values())), calls, state


def test_batch_mode_asks_easyeda_after_the_reads_answer():
    # --datasheet-batch: EasyEDA, asked last, waited for the batch; the held read's pins refuse its land
    held = CC.held({"status": "disagreed", "checks": [], "fields": {}})
    held.read_pins = NINE
    it, calls, state = _batch(held)
    assert calls == ["TPS1234DSGR"], calls               # (once, after the batch)
    tried = it["librarian"]["tried"]
    assert any("waits for the datasheet batch's answer" in t for t in tried), tried
    assert any("it has no pad 9, a lead the datasheet's read lists" in t for t in tried), tried
    assert it["source"]["footprint"] is None and it["source"]["symbol"] is None and it["status"] == "held", it["source"]
    assert "read_pins" not in state and "easyeda_answer" not in state


def test_batch_mode_easyeda_builds_when_the_read_fails_but_waits_while_it_is_pending():
    it, calls, _ = _batch(D.DatasheetError("no PDF"))       # a failed read: EasyEDA is asked, as without a batch
    assert calls == ["TPS1234DSGR"] and it["source"]["footprint"] == "easyeda:C3003", (calls, it["source"])
    it, calls, state = _batch("pending: batch msgbatch_1 still running")
    assert calls == [] and it["source"]["footprint"] is None, (calls, it["source"])   # the next run collects it
    assert any("not asked yet: the datasheet batch's answer is not in" in t for t in it["librarian"]["tried"])
    assert "easyeda_answer" not in state


def test_batch_mode_a_read_that_comes_back_built_is_used_not_easyeda():
    # before: EasyEDA, asked in the source loop while the read waited for its batch, built both halves, and the read
    # that came back had nothing left to build. Now it is asked only for a half the read did not build.
    run = object.__new__(L.Run)
    st = {"name": "U1", "symbol": None, "footprint": None, "tried": [], "review": [], "verify": []}
    run.waiting = [(st, {"key": "J1", "url": "u", "where": "w", "part": "U1", "name": "U1"}, "fp", "sym")]
    run.reader = _BatchReader({"spec": {}, "sidecar": {"via": "batch"}})
    run.easyeda_after(st, ("item", "ln", "row", "", "U1", "fp", "sym"))
    asked = []

    def put(self, st, res, job, fp_name, sym_name, how=""):
        st["symbol"], st["footprint"] = {"source": "datasheet:u"}, {"source": "datasheet:u"}
    with mock.patch.object(L.Run, "put_datasheet", put), \
            mock.patch.object(L.Run, "src_easyeda", lambda self, st, *a: asked.append(a)):
        run.flush_datasheets(log=lambda *a: None)
    assert asked == [] and st["footprint"]["source"] == "datasheet:u", (asked, st)
    assert run._easyeda_after == {} and run.waiting == []
    # the read built only the symbol: EasyEDA is asked for the land
    st2 = dict(st, symbol=None, footprint=None)
    run.waiting = [(st2, {"key": "J1", "url": "u", "where": "w", "part": "U1", "name": "U1"}, "fp", "sym")]
    run.easyeda_after(st2, ("item", "ln", "row", "", "U1", "fp", "sym"))

    def put_symbol(self, st, res, job, fp_name, sym_name, how=""):
        st["symbol"] = {"source": "datasheet:u"}
    with mock.patch.object(L.Run, "put_datasheet", put_symbol), \
            mock.patch.object(L.Run, "src_easyeda", lambda self, st, *a: asked.append(a)):
        run.flush_datasheets(log=lambda *a: None)
    assert asked == [("item", "ln", "row", "", "U1", "fp", "sym")], asked


def _ee_r0603():
    """EasyEDA's chip resistor R0603, its pads numbered as the standard land and sized otherwise ("standard" verdict),
    whose listing says 0805."""
    e = TL.ee_as("RESX10K", "C1592")
    u = lambda mm: round(mm / EC.U, 4)
    pad = lambda n, x: f"PAD~RECT~{4000 + u(x)}~3000~{u(0.9)}~{u(0.95)}~1~~{n}~0~~0~g{n}~0~~Y~0"
    pd = e["result"]["packageDetail"]
    pd["dataStr"] = {"head": {"x": 4000, "y": 3000, "c_para": {"package": "R0603"}}, "shape": [pad(1, -0.8), pad(2, 0.8)]}
    pd["title"] = "R0603"
    e["result"]["dataStr"]["head"]["c_para"]["package"] = "R0603"
    e["result"]["description"] = "RES 10K OHM 1% 1/8W 0805"
    return e


class _JLC(TL.FakeHTTP):
    def post(self, url, body, headers=None, **kw):
        from ecadlib.httpcache import Response
        self.calls.append(url)
        item = {"componentCode": "C1592", "componentModelEn": "RESX10K", "componentBrandEn": "ACME",
                "componentSpecificationEn": "", "describe": "RES 10K OHM 1% 1/8W 0805"}
        return Response(200, json.dumps({"data": {"componentPageInfo": {"list": [item]}}}))


def test_batch_mode_checks_the_line_once_easyeda_has_built_its_land():
    # the checks once the sources are done (the line's clashes, a package only the BOM names, the description) ran
    # before the batch's answer and EasyEDA's late land: a chip resistor whose listing says 0805, built on EasyEDA's
    # R0603 (the standard land, "numbered alike"), came out ready in batch mode; held, as without a batch
    line = "R1,1,10k,,ACME,RESX10K,C1592,Resistor,https://example.com/r.pdf"

    def fail(self, st, *a):
        raise D.DatasheetError("no PDF")
    for batch in (False, True):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(L.Run, "src_datasheet", _queue if batch else fail), \
                mock.patch.object(L.Run, "easyeda_model", lambda self, st, data, lcsc: None):
            items, _ = TL.run(d, _JLC({"C1592": _ee_r0603()}), bom=T.HEAD + "\n" + line + "\n",
                              sources=["kicad", "standard", "datasheet", "easyeda"],
                              **({"reader": _BatchReader(D.DatasheetError("no PDF"))} if batch else {}))
        it = next(iter(items.values()))
        assert it["source"]["footprint"] == "standard:Resistor_SMD:R_0603_1608Metric", (batch, it["source"])
        assert it["status"] == "held" and any("LCSC number C1592 says 0805" in v for v in it.get("verify", [])), \
            (batch, it["status"], it.get("verify"))


def test_batch_mode_easyedas_fetch_is_in_the_lock():
    # EasyEDA asked after the batch fetches its component then: library.lock.json keeps it (rebuild --check)
    with tempfile.TemporaryDirectory() as d, \
            mock.patch.object(L.Run, "src_datasheet", _queue), \
            mock.patch.object(L.Run, "easyeda_model", lambda self, st, data, lcsc: None):
        TL.run(d, T._http(), bom=T.HEAD + "\n" + LINE + "\n", sources=["standard", "datasheet", "easyeda"],
               reader=_BatchReader(D.DatasheetError("no PDF")))
        state = json.loads((Path(d) / "out" / "librarian_state.json").read_text(encoding="utf-8"))
    st = next(iter(state.values()))
    assert st["footprint"]["source"] == "easyeda:C3003", st["footprint"]
    assert any("/C3003/" in i["url"] for i in st.get("inputs") or []), st.get("inputs")


# ---------------------------------------------------------------- third review (2026-12-08)
def _spec_res(spec, pins):
    return {"spec": spec, "sidecar": {"pins": [{"num": n, "name": nm} for n, nm in pins]}}


def _land(nums):
    return "(footprint \"X\" " + " ".join(f'(pad "{n}" smd rect (at {i} 0) (size 0.5 0.5) (layers "F.Cu"))'
                                          for i, n in enumerate(nums)) + ")"


def test_the_exposed_pad_counts_though_the_pin_table_leaves_it_out():
    # a 16-pin VQFN whose pin table lists the leads only: the read builds its thermal pad as 17 all the same, so a
    # land with no pad 17 (an EasyEDA land numbering the pad 16, or "EP") is not the read's numbering
    leads = [(str(i), f"P{i}") for i in range(1, 17)]
    qfn = {"package_type": "qfn", "pin_count": 16, "exposed_pad": {"length": 1.7, "width": 1.7}}
    want = [str(i) for i in range(1, 18)]
    assert D.read_pin_numbers(_spec_res(qfn, leads)) == want
    assert D.read_pin_numbers(_spec_res(qfn, leads + [("17", "GND")])) == want          # (listed once)
    assert EK.read_pins_problem(_land([str(i) for i in range(1, 17)] + ["EP"]), want) == \
        "no pad 17, a lead the datasheet's read lists"
    assert EK.read_pins_problem(_land(want), want) is None
    # the read's own number for it
    got = D.read_pin_numbers(_spec_res(dict(qfn, exposed_pad={"length": 1.7, "width": 1.7, "number": "0"}), leads))
    assert got == [str(i) for i in range(1, 17)] + ["0"], got
    # not known, so not asked: no pad, a tab, pin_count + 1 a lead's number (gap-numbered leads: the builder asks the
    # read for the number), a name for a number
    assert D.read_pin_numbers(_spec_res(dict(qfn, exposed_pad=None), leads)) == want[:16]
    assert D.read_pin_numbers(_spec_res(dict(qfn, tab={"number": "2"}), leads)) == want[:16]
    gap = {"package_type": "gullwing", "pin_count": 14, "exposed_pad": {"length": 2, "width": 2},
           "pin_positions": [{"number": str(i)} for i in list(range(1, 13)) + [15, 16]]}
    gap_leads = [(str(i), "x") for i in list(range(1, 13)) + [15, 16]]
    assert D.read_pin_numbers(_spec_res(gap, gap_leads)) == [n for n, _ in gap_leads]
    assert D.read_pin_numbers(_spec_res(dict(qfn, exposed_pad={"length": 1, "width": 1, "number": "EP"}), leads)) == \
        want[:16]


def test_leads_joined_to_the_pad_group_even_when_the_pads_row_is_left_out():
    # FDMT800100DC's shape read as a real result (datasheet.process): with or without the drain pad's row in the pin
    # table, the read numbers the pad 9 and joins leads 5-8 to it; KiCad's TDSON-8-1 land (one pad 5) fits, FDMT's
    # EasyEDA land (5-8 apart, the pad numbered 8) does not
    from tests import test_merged_pads_sides_1029 as M
    row = [{"num": str(i), "name": n} for i, n in enumerate("SSSGDDDD", 1)]
    for pins in (row + [{"num": "9", "name": "D"}], row):
        res = D.process(M.ext_for(M.tdson(), pins), "BSC000N00", "http://example.com/ds.pdf")
        got, groups = D.read_pin_numbers(res), D.read_pin_groups(res)
        assert got == NINE and groups == [["5", "6", "7", "8", "9"]], (got, groups)
        assert EK.read_pins_problem(_land(["1", "2", "3", "4", "5"]), got, groups) is None
        assert EK.read_pins_problem(_land([str(i) for i in range(1, 9)] + ["8"]), got, groups) == \
            "no pad 9, a lead the datasheet's read lists"


def test_a_tab_or_mounting_pads_after_the_signal_pins_are_no_lead():
    # pin_count counts the signal pins only (the schema): a SOT-223 read that lists its tab as 4 (no spec.tab), a
    # connector's mounting pads listed as 5 and 6, a TO-220's tab named so: none is a lead a land must number so
    sot = _spec_res({"pin_count": 3}, [("1", "GND"), ("2", "VOUT"), ("3", "VIN"), ("4", "VOUT")])
    assert D.read_pin_numbers(sot) == ["1", "2", "3"]
    assert EK.read_pins_problem(_land(["1", "2", "3", "2"]), D.read_pin_numbers(sot)) is None    # KiCad's TabPin2
    usb = _spec_res({"pin_count": 4}, [("1", "VBUS"), ("2", "D-"), ("3", "D+"), ("4", "GND"), ("5", "GND"),
                                       ("6", "GND")])
    assert D.read_pin_numbers(usb) == ["1", "2", "3", "4"]
    for name in ("TAB (Drain)", "Drain (tab)", "Heatsink", "TAB"):
        to220 = _spec_res({}, [("1", "G"), ("2", "D"), ("3", "S"), ("4", name)])
        assert D.read_pin_numbers(to220) == ["1", "2", "3"], name
    # a lead named so stays a lead: a tab numbered among the leads, and the leads within pin_count
    assert D.read_pin_numbers(_spec_res({}, [("1", "G"), ("2", "TAB"), ("3", "S")])) == ["1", "2", "3"]
    assert D.read_pin_numbers(_spec_res({"pin_count": 8}, [(str(i), "GND") for i in range(1, 9)])) == \
        [str(i) for i in range(1, 9)]


def test_the_exposed_pad_is_never_cut_however_it_is_listed():
    # review 4: MC33063MNTXG's real read (DFN-8, the pad's size not read so no exposed_pad in the spec) lists "9 EP";
    # a QFN's pad named "Heatsink (GND)" or "TAB (GND)"; a QFN read with pin_count 15 for 16 leads: the pad stays a pad
    # the land must number, so a land with none (or one named "EP") is refused
    eight = [(str(i), f"P{i}") for i in range(1, 9)]
    dfn = {"package_type": "qfn", "pin_count": 8}
    assert D.read_pin_numbers(_spec_res(dfn, eight + [("9", "EP")])) == NINE
    for name in ("Heatsink (GND)", "Exposed pad / heat slug", "TAB (GND)", "GND"):
        qfn = {"package_type": "qfn", "pin_count": 16, "exposed_pad": {"length": 1.7, "width": 1.7}}
        got = D.read_pin_numbers(_spec_res(qfn, [(str(i), "x") for i in range(1, 17)] + [("17", name)]))
        assert got == [str(i) for i in range(1, 18)], (name, got)
    short = {"package_type": "qfn", "pin_count": 15, "exposed_pad": {"length": 1.7, "width": 1.7}}
    assert "17" in D.read_pin_numbers(_spec_res(short, [(str(i), "x") for i in range(1, 17)] + [("17", "GND")]))
    # a leaded package's pad named so, listed past pin_count (SOIC-8 with a thermal pad whose size was not read)
    so8 = {"package_type": "gullwing", "pin_count": 8}
    assert D.read_pin_numbers(_spec_res(so8, eight + [("9", "Thermal pad")])) == NINE
    assert EK.read_pins_problem(_land([str(i) for i in range(1, 9)] + ["EP"]), NINE) == \
        "no pad 9, a lead the datasheet's read lists"


def test_joined_rows_must_be_one_net_to_group():
    # review 4: joined leads named D1, D1, D2, D2 are not one net (merge_pins calls it implausible): no group, so a
    # land with one pad for them is refused
    from tests import test_merged_pads_sides_1029 as M
    pins = [{"num": str(i), "name": n} for i, n in enumerate(["S", "S", "S", "G", "D1", "D1", "D2", "D2"], 1)]
    res = D.process(M.ext_for(M.tdson(), pins + [{"num": "9", "name": "D1"}]), "BSC000N00", "http://example.com/x.pdf")
    assert D.read_pin_groups(res) == [], D.read_pin_groups(res)
    assert EK.read_pins_problem(_land(["1", "2", "3", "4", "5"]), D.read_pin_numbers(res), D.read_pin_groups(res)) \
        == "no pads 6, 7, 8, 9, leads the datasheet's read lists"
    for odd in ({"spec": {"joined_pins": ["5"]}}, {"spec": M.tdson(), "sidecar": {"pins": [{"num": "6", "name": "D"}]}}):
        assert D.read_pin_groups(odd) == [], odd


def test_a_pad_table_reads_pads_count():
    # review 4: a custom read whose pad table draws pads 1-9 (FDMT800100DC's land) but whose pin table lists the
    # three nets (1 G, 2 S, 3 D): the read's own pads are the ones a land must number; mounting pads are not
    table = {"unit": "mm", "y_axis": "down", "pads": [{"number": str(i), "x": i, "y": 0, "w": 0.5, "h": 0.5}
                                                     for i in range(1, 10)]
             + [{"number": "MP", "x": 20, "y": 0, "w": 1, "h": 1}]}
    res = _spec_res({"package_type": "custom", "pin_count": 3, "pad_table": table}, [("1", "G"), ("2", "S"), ("3", "D")])
    assert D.read_pin_numbers(res) == NINE, D.read_pin_numbers(res)
    assert EK.read_pins_problem(_land([str(i) for i in range(1, 9)] + ["8", "3"]), D.read_pin_numbers(res)) == \
        "no pad 9, a lead the datasheet's read lists"
    bad = _spec_res({"pad_table": {"arrays": [{"count": "x"}]}}, [("1", "A")])
    assert D.read_pin_numbers(bad) == ["1"]


def test_a_lead_the_reads_own_land_has_no_pad_for_is_not_asked():
    # review 4: BD33FC0FP (TO-252): the read lists 1 VCC, 2 N.C. (the cut middle lead), 3 VOUT and the tab 4, and
    # places leads 1 and 3 itself (pin_positions); the maker's land (1, 3, 4) has no pad 2, nor has the read's own
    res = _spec_res({"package_type": "gullwing", "pin_count": 3, "tab": {"number": "4"},
                     "pin_positions": [{"number": "1", "side": "L", "offset": -2.3},
                                       {"number": "3", "side": "L", "offset": 2.3}]},
                    [("1", "VCC"), ("2", "N.C."), ("3", "VOUT"), ("4", "GND")])
    assert D.read_pin_numbers(res) == ["1", "3"], D.read_pin_numbers(res)
    assert EK.read_pins_problem(_land(["1", "3", "4"]), D.read_pin_numbers(res)) is None
    # review 5: a no-connect lead the read's own land has (BAT160A's SOT-223 lead 2, LP38693MP's SOT-223-5 lead 2) is a
    # lead: a land with no pad there is refused (the rule was "any no-connect lead of a tab package")
    for name, pc, leads, tab in (("SOT-223-3_TabPin4", 4, ["1", "2", "3"], "4"),
                                 ("SOT-223-5_3.56x6.5mm_P1.5mm", 5, ["1", "2", "3", "4"], "5")):
        pos = [{"number": n, "side": "L", "offset": i} for i, n in enumerate(leads)]
        rows = [(n, "N/C" if n == "2" else f"P{n}") for n in leads] + [(tab, "GND")]
        got = D.read_pin_numbers(_spec_res({"package_type": "gullwing", "pin_count": pc, "tab": {"number": tab},
                                            "name": name, "pin_positions": pos}, rows))
        assert got == leads, (name, got)
        assert EK.read_pins_problem(_land([x for x in leads if x != "2"] + [tab]), got) == \
            "no pad 2, a lead the datasheet's read lists", name
    # no pin_positions (a standard layout builds every lead): a no-connect lead is a lead, tab or none
    assert D.read_pin_numbers(_spec_res({"package_type": "gullwing", "pin_count": 3, "tab": {"number": "4"}},
                                        [("1", "VCC"), ("2", "N.C."), ("3", "VOUT"), ("4", "GND")])) == ["1", "2", "3"]
    assert D.read_pin_numbers(_spec_res({"package_type": "gullwing", "pin_count": 8},
                                        [(str(i), "NC" if i == 7 else "x") for i in range(1, 9)])) == \
        [str(i) for i in range(1, 9)]
    # a pad table is the read's own land too: a pin row it has no pad for is not asked (BD33FC0FP read from its land
    # pattern, the pin table naming 2 GND), its exposed pad's row is
    table = {"unit": "mm", "y_axis": "down", "pads": [{"number": "1", "x": -5, "y": -2.3, "w": 2.2, "h": 1.2},
                                                     {"number": "3", "x": -5, "y": 2.3, "w": 2.2, "h": 1.2},
                                                     {"number": "4", "x": 1.3, "y": 0, "w": 6.4, "h": 5.8}]}
    res = _spec_res({"package_type": "custom", "pin_count": 3, "pad_table": table},
                    [("1", "VCC"), ("2", "GND"), ("3", "VO")])
    assert D.read_pin_numbers(res) == ["1", "3", "4"], D.read_pin_numbers(res)
    assert EK.read_pins_problem(_land(["1", "4", "3"]), D.read_pin_numbers(res)) is None
    res = _spec_res({"package_type": "custom", "pin_count": 3, "pad_table": table},
                    [("1", "VCC"), ("3", "VO"), ("5", "Exposed pad")])
    assert D.read_pin_numbers(res) == ["1", "3", "5", "4"], D.read_pin_numbers(res)


def test_a_read_number_with_leading_zeros_is_that_pad_but_a_lands_is_not():
    # a datasheet that prints "01" means pad 1; a land numbered "01" is not pad 1 to the benchmark's scorer (it compares
    # pad numbers as text), so a read listing 1-8 still refuses a land numbered 01-08 (review 4)
    pins = D.read_pin_numbers(_spec_res({}, [("01", "A"), ("02", "B"), ("03", "C"), ("04", "D")]))
    assert EK.read_pins_problem(_land(["1", "2", "3", "4"]), pins) is None
    assert EK.read_pins_problem(_land(["1", "2", "A1"]), ["01", "2", "A01"]) is None
    assert EK.read_pins_problem(_land(["01", "02", "A01"]), ["1", "2", "A1"]) == \
        "no pads 1, 2, A1, leads the datasheet's read lists"
    assert EK.read_pins_problem(_land(["1", "2", "3"]), ["0"]) == "no pad 0, a lead the datasheet's read lists"
    assert EK.read_pins_problem(_land(["0", "1"]), ["00", "1"]) is None


def test_odd_reads_never_stop_the_read():
    # an exception in read_pin_numbers would escape Reader.flush and stop a whole batch run
    huge = {"spec": {"pin_count": 1}, "sidecar": {"pins": [{"num": "1"}, {"num": "9" * 5000}]}}
    assert D.read_pin_numbers(huge) == ["1"]
    for spec in ({"pin_count": True, "exposed_pad": {"length": 1}}, {"pin_count": "8", "exposed_pad": {"a": 1}},
                 {"exposed_pad": [1]}, {"tab": 4}, {"pin_count": 2, "exposed_pad": {"length": 1},
                                                    "pin_positions": "x"}):
        assert isinstance(D.read_pin_numbers({"spec": spec, "sidecar": {"pins": [{"num": "1"}]}}), list), spec
        assert isinstance(D.read_pin_groups({"spec": spec}), list), spec


def test_a_land_the_boms_package_vouches_for_is_built_held_naming_the_lead():
    # the BOM names SOIC-8 (a standard land of its own: no standard source asked); the held read lists 1-9: the land
    # is built as before, and held saying which lead the read lists that it has no pad for
    with mock.patch.object(L.Run, "easyeda_model", lambda self, st, data, lcsc: None):
        it = T._run(T.IC, ["datasheet", "easyeda"], datasheet=_held(NINE))[0]
    assert it["source"]["footprint"] in ("easyeda:C3003", "standard:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"), it["source"]
    line = "footprint: the land built has no pad 9, a lead the datasheet's read lists: check the package against " \
           "the datasheet"
    assert any(line in r for r in it.get("hold_reasons") or []), it.get("hold_reasons")
    from ecadlib import messages as M
    assert M.explain("verify: " + line)["code"] == "librarian.read_lead_no_pad"


def test_estimate_only_leaves_easyeda_for_the_run_that_reads_it():
    # `ecadlib datasheet estimate` prices the reads and sends nothing: EasyEDA, built then, would leave the part done,
    # so the batch run after it skipped the part and never read it. Now it is asked on the run that reads it, with a
    # batch or without one (review 5: Bedrock, an OpenAI endpoint and --no-batch read with no batch)
    for batch in (True, False):
        it, calls, state = _batch("estimate only", batch=batch, defer=True)
        assert calls == [] and it["source"]["footprint"] is None, (batch, calls, it["source"])
        assert any("not asked yet: `ecadlib datasheet estimate`" in t for t in it["librarian"]["tried"]), \
            it["librarian"]["tried"]
    # review 6: nor when the read is never queued (no datasheet link known: the estimate does not search for one)
    def no_link(self, st, *a):
        raise D.DatasheetError("no datasheet URL known")
    with mock.patch.object(L.Run, "src_datasheet", no_link), \
            mock.patch.object(L.Run, "easyeda_model", lambda self, st, data, lcsc: None), \
            tempfile.TemporaryDirectory() as d:
        items, _ = TL.run(d, T._http(), bom=T.HEAD + "\n" + LINE + "\n", sources=["standard", "datasheet", "easyeda"],
                          reader=_BatchReader("estimate only", True, True))
        it = next(iter(items.values()))
        assert it["source"]["footprint"] is None and it["source"]["symbol"] is None, it["source"]
        items, _ = TL.run(d, T._http(), bom=T.HEAD + "\n" + LINE + "\n", sources=["standard", "datasheet", "easyeda"],
                          reader=_BatchReader("estimate only", True, False))   # the run after it: not skipped as done
        assert next(iter(items.values()))["source"]["footprint"] == "easyeda:C3003"
    # the app's free pass (an estimate before the app's own read, with the datasheet source alone: the web UI, MCP,
    # the Altium menu) asks EasyEDA now, as before (review 4: tests/test_e2e.py's MCP run)
    for batch in (True, False):
        it, calls, state = _batch("estimate only", batch=batch)
        assert calls == ["TPS1234DSGR"] and it["source"]["footprint"] == "easyeda:C3003", (batch, calls, it["source"])


@lite
def test_the_estimate_command_tells_the_librarian_to_leave_easyeda(tmp_path):
    # the flag is the estimate command's own, not the reader's batch (review 5)
    bom = tmp_path / "bom.csv"
    bom.write_text(T.HEAD + "\n" + LINE + "\n", encoding="utf-8")
    seen = []

    def run(*a, reader=None, **kw):
        seen.append((reader.estimate_only, reader.batch, reader.defer_easyeda))
        return []
    with mock.patch.object(L, "run", run):
        for argv, estimate in ((["--no-batch"], True), ([], True), (["--estimate", "--no-batch"], False)):
            D.batch_main([str(bom), "-o", str(tmp_path / "out"), "--cache", str(tmp_path / "cache")] + argv,
                         estimate=estimate)
    assert seen == [(True, False, True), (True, True, True), (True, False, True)], seen
    assert D.Reader(tmp_path / "o2", tmp_path / "cache", key=None, estimate=True, log=lambda *a: None).defer_easyeda \
        is False                                      # (the app's readers: EasyEDA asked in their free pass)


def test_batch_mode_says_easyeda_was_not_needed_when_the_read_built_the_part():
    run = object.__new__(L.Run)
    st = {"name": "U1", "symbol": None, "footprint": None, "tried": [], "review": [], "verify": []}
    run.waiting = [(st, {"key": "J1", "url": "u", "where": "w", "part": "U1", "name": "U1"}, "fp", "sym")]
    run.reader = _BatchReader({"spec": {}, "sidecar": {"via": "batch"}})
    run.easyeda_after(st, ("item", "ln", "row", "", "U1", "fp", "sym"))

    def put(self, st, res, job, fp_name, sym_name, how=""):
        st["symbol"], st["footprint"] = {"source": "datasheet:u"}, {"source": "datasheet:u"}
    with mock.patch.object(L.Run, "put_datasheet", put):
        run.flush_datasheets(log=lambda *a: None)
    assert "easyeda: not needed (the other sources built the part)" in st["tried"], st["tried"]


def test_a_check_that_fails_after_the_batch_holds_the_part_with_a_known_sentence():
    run = object.__new__(L.Run)
    st = {"name": "U1", "symbol": None, "footprint": None, "tried": [], "review": [], "verify": []}
    run.waiting = [(st, {"key": "J1", "url": "u", "where": "w", "part": "U1", "name": "U1"}, "fp", "sym")]
    run.reader = _BatchReader(D.DatasheetError("no PDF"))
    run.reader.cfg = {"folder": None}
    run._finish_after = {id(st): ("item", "ln", "row", "")}

    def boom(self, *a):
        raise TypeError("odd line")
    with mock.patch.object(L.Run, "finish_part", boom), \
            mock.patch.object(L.Run, "read_failed", lambda self, *a, **k: None):
        run.flush_datasheets(log=lambda *a: None)
    assert st["verify"] == ["check: the line check could not read this line (TypeError): check the part by hand"], \
        st["verify"]
    from ecadlib import messages as M
    assert M.explain("verify: " + st["verify"][0])["code"] == "librarian.check_failed"


# ---------------------------------------------------------------- fifth review (2026-12-08)
def test_a_pad_tables_thermal_pad_counts():
    # footprint_adv.PIN_ROLES: a pad table's drain pad marked role thermal is the read's pad 9 (an FDMT800100DC-like
    # land), so a land numbering it 8 is refused
    table = {"unit": "mm", "y_axis": "down",
             "pads": [{"number": str(i), "x": i, "y": 0, "w": 0.5, "h": 0.5} for i in range(1, 9)]
             + [{"number": "9", "x": 4, "y": 3, "w": 5, "h": 4, "role": "thermal"},
                {"number": "10", "x": 9, "y": 9, "w": 1, "h": 1, "role": "mount"}]}
    res = _spec_res({"package_type": "custom", "pin_count": 8, "pad_table": table},
                    [(str(i), "D" if i > 4 else "S") for i in range(1, 9)])
    assert D.read_pin_numbers(res) == NINE, D.read_pin_numbers(res)
    assert EK.read_pins_problem(_land([str(i) for i in range(1, 9)] + ["8"]), NINE) == \
        "no pad 9, a lead the datasheet's read lists"


def test_a_tab_row_named_as_a_pad_stays_a_pad_the_land_must_number():
    # review 6 (review 5 had the tab win): a SOT-223 read whose spec numbers the tab 4 after the leads and whose pin
    # table calls it a pad, or whose own pad table draws it, asks for pad 4: the benchmark numbers BAT160A's tab 4, so a
    # land numbering it 2 (KiCad's TabPin2) is held, not built; a tab row named plainly is still no lead
    for name in ("Thermal pad (VOUT)", "Exposed pad", "TAB/PAD", "Tab (thermal pad)", "PAD"):
        res = _spec_res({"package_type": "gullwing", "pin_count": 3, "tab": {"number": "4"}},
                        [("1", "GND"), ("2", "VOUT"), ("3", "VIN"), ("4", name)])
        assert D.read_pin_numbers(res) == ["1", "2", "3", "4"], (name, D.read_pin_numbers(res))
        assert EK.read_pins_problem(_land(["1", "2", "3", "2"]), D.read_pin_numbers(res)) == \
            "no pad 4, a lead the datasheet's read lists", name
        assert EK.read_pins_problem(_land(["1", "2", "3", "4"]), D.read_pin_numbers(res)) is None, name
    res = _spec_res({"package_type": "gullwing", "pin_count": 3, "tab": {"number": "4"}},
                    [("1", "GND"), ("2", "VOUT"), ("3", "VIN"), ("4", "VOUT")])
    assert D.read_pin_numbers(res) == ["1", "2", "3"], D.read_pin_numbers(res)
    table = {"unit": "mm", "y_axis": "down", "pads": [{"number": "1", "x": -5, "y": -2.3, "w": 2.2, "h": 1.2},
                                                     {"number": "3", "x": -5, "y": 2.3, "w": 2.2, "h": 1.2},
                                                     {"number": "4", "x": 1.3, "y": 0, "w": 6.4, "h": 5.8}]}
    res = _spec_res({"package_type": "custom", "pin_count": 3, "tab": {"number": "4"}, "pad_table": table},
                    [("1", "VCC"), ("3", "VO"), ("4", "GND")])
    assert EK.read_pins_problem(_land(["1", "2", "3"]), D.read_pin_numbers(res)) == \
        "no pad 4, a lead the datasheet's read lists"


def test_a_signal_pin_with_a_pad_word_does_not_move_the_cut():
    # "Thermal Flag" (pin 3) is a signal pin, not the exposed pad: the mounting pad listed 9 past pin_count 8 is still
    # cut, and the name is no exposed pad's
    res = _spec_res({"package_type": "gullwing", "pin_count": 8},
                    [(str(i), "Thermal Flag" if i == 3 else f"P{i}") for i in range(1, 9)] + [("9", "GND")])
    assert D.read_pin_numbers(res) == [str(i) for i in range(1, 9)], D.read_pin_numbers(res)
    for name in ("Thermal Flag", "TS (thermal sense)", "THERMAL SHUTDOWN", "SLEEP", "VEP", "SPAD", "EPWM"):
        assert not D.EP_NAME.search(name), name
    for name in ("EP", "EP1", "GND/EP", "E.P.", "ePad", "Exposed Thermal Pad", "THERMAL_PAD", "PowerPAD", "DAP (GND)",
                 "Heat slug", "Die attach paddle", "GND PAD", "Drain (exposed pad)"):
        assert D.EP_NAME.search(name), name
    # an exposed pad listed past pin_count is kept even so
    res = _spec_res({"package_type": "gullwing", "pin_count": 8},
                    [(str(i), "Thermal Flag" if i == 3 else f"P{i}") for i in range(1, 9)] + [("9", "GND/EP")])
    assert D.read_pin_numbers(res) == NINE, D.read_pin_numbers(res)


def test_a_connectors_mounting_pads_named_pad_are_no_lead():
    # "Fixing pad", "Ground pad (shell)", "Solder pad (mechanical)": mounting pads past pin_count, not an exposed pad
    # the land must number (KiCad numbers them MP); an exposed pad named with such a word stays one
    for name in ("Fixing pad", "Reinforcement pad", "Solder pad (mechanical)", "Support pad", "Ground pad (shell)"):
        res = _spec_res({"package_type": "connector", "pin_count": 4},
                        [(str(i), f"P{i}") for i in range(1, 5)] + [("5", name), ("6", name)])
        assert D.read_pin_numbers(res) == ["1", "2", "3", "4"], (name, D.read_pin_numbers(res))
        assert EK.read_pins_problem(_land(["1", "2", "3", "4", "MP", "MP"]), D.read_pin_numbers(res)) is None, name
    res = _spec_res({"package_type": "gullwing", "pin_count": 8},
                    [(str(i), f"P{i}") for i in range(1, 9)] + [("9", "Exposed pad (connect to case or shield)")])
    assert D.read_pin_numbers(res) == NINE, D.read_pin_numbers(res)
    # a lead whose function names the shield is a lead (Neutrik NC3FAAV1-0's real read: "1 (GND/SHIELD)")
    res = _spec_res({"package_type": "connector", "pin_count": 3}, [("1", "1 (GND/SHIELD)"), ("2", "2"), ("3", "3")])
    assert D.read_pin_numbers(res) == ["1", "2", "3"], D.read_pin_numbers(res)


def test_a_pads_row_that_names_no_net_does_not_split_the_joined_leads():
    # TDSON joined 5-8 "D" with the pad's row named only "EP" or "Exposed Pad": still one group, so KiCad's TDSON-8-1
    # land (one pad 5) fits; a row naming another net does split it
    from tests import test_merged_pads_sides_1029 as M
    for padname, grouped in (("EP", True), ("Exposed Pad", True), ("Thermal pad (drain)", True), ("D", True),
                             ("S", False)):
        pins = [{"num": str(i), "name": n} for i, n in enumerate("SSSGDDDD", 1)] + [{"num": "9", "name": padname}]
        res = D.process(M.ext_for(M.tdson(), pins), "BSC000N00", "http://example.com/x.pdf")
        groups = D.read_pin_groups(res)
        assert groups == ([["5", "6", "7", "8", "9"]] if grouped else []), (padname, groups)
        assert (EK.read_pins_problem(_land(["1", "2", "3", "4", "5"]), D.read_pin_numbers(res), groups) is None) \
            == grouped, padname


def test_a_lands_numbers_are_compared_as_written():
    # the benchmark's scorer compares pad numbers as text: a land's "a1" is not ball A1 (the read's "a1" is)
    assert EK.read_pins_problem(_land(["a1", "A2"]), ["A1", "A2"]) == "no pad A1, a lead the datasheet's read lists"
    assert EK.read_pins_problem(_land(["A1", "A2"]), ["a1", "A2"]) is None


# ---------------------------------------------------------------- sixth review (2026-12-08)
def test_a_pad_tables_drain_pad_numbered_ep_or_left_out_still_asks_pad_9():
    # FDMT800100DC read from its land pattern, the pin table naming the drain pad's row "9 D" by its net as the prompt
    # asks, the pad table numbering that pad EP or leaving it out: 9 is past the read's own leads, so no cut lead, and
    # EasyEDA's real land (C891112: pads 1-8, 8, 3, no 9) is refused as before
    pads = [{"number": str(i), "x": i, "y": 0, "w": 1.25, "h": 1.2} for i in range(1, 9)]
    pins = [(str(i), n) for i, n in enumerate("GSSSDDDDD", 1)]
    easyeda = _land([str(i) for i in range(1, 9)] + ["8", "3"])
    for drain in ([{"number": "EP", "x": 4, "y": 3, "w": 7, "h": 5.5, "role": "thermal"}], []):
        res = _spec_res({"package_type": "custom", "pin_count": 8, "pad_table": {"unit": "mm", "pads": pads + drain}},
                        pins)
        assert "9" in D.read_pin_numbers(res), (drain, D.read_pin_numbers(res))
        assert EK.read_pins_problem(easyeda, D.read_pin_numbers(res)) == "no pad 9, a lead the datasheet's read lists"
    # a row below the read's own top lead that its land has no pad for is a cut lead (BD33FC0FP's 2), one past the
    # leads within a pin_positions read too
    pos = {"package_type": "gullwing", "pin_count": 3, "tab": {"number": "4"},
           "pin_positions": [{"number": "1", "side": "L", "offset": -2.3}, {"number": "3", "side": "L", "offset": 2.3}]}
    got = D.read_pin_numbers(_spec_res(pos, [("1", "A"), ("2", "N.C."), ("3", "B"), ("5", "C")]))
    assert got == ["1", "3", "5"], got


def test_an_exposed_pad_numbered_0_moves_no_lead_past_pin_count():
    leads = [(str(i), f"P{i}") for i in range(1, 9)]
    spec = {"package_type": "gullwing", "pin_count": 8, "exposed_pad": {"length": 2, "width": 2, "number": "0"}}
    got = D.read_pin_numbers(_spec_res(spec, [("0", "EP")] + leads))
    assert got == ["0"] + [n for n, _ in leads], got
    assert EK.read_pins_problem(_land([str(i) for i in range(0, 8)]), got) == "no pad 8, a lead the datasheet's read lists"


def test_long_pin_names_are_read_in_linear_time():
    import time
    for word in ("thermal", "power", "heat", "Exposed", "die"):
        name = word + " " * 30000 + "x"
        t = time.perf_counter()
        D.EP_NAME.search(name), D.EP_STRONG.search(name), D.TAB_NAME.search(name), D.MOUNT_WORD.search(name)
        assert time.perf_counter() - t < 0.5, word
    t = time.perf_counter()
    D.read_pin_numbers(_spec_res({"pin_count": 2}, [("1", "thermal" + "-" * 20000 + " " * 20000), ("2", "B")]))
    assert time.perf_counter() - t < 1, time.perf_counter() - t


if __name__ == "__main__":
    import sys
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS", name)
            except Exception as e:
                fails += 1
                print("FAIL", name, repr(e)[:300])
    sys.exit(1 if fails else 0)
