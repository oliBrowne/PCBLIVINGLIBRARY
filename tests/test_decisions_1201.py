"""Oliver's four decisions of 2026-12-01 on the code review of 2026-11-25 ("yes to all four"):
1. your assistant's second read (reader = "assistant") is the same assistant reading the same PDF: self-checked,
   never an independent source (D4);
2. the maker's land is kept only when each pad covers its lead's foot by the package table's numbers, or the land
   drawing's printed numbers confirm the read's land; otherwise KiCad's land stays (R3);
3. `ecadlib confirm` is answered on the local page, never by whatever holds a terminal (X1);
4. the no-person spending cap comes only from your own settings, never from a rules file in a parent folder (X2).
Plain functions: python3 -m tests.run_all test_decisions_1201"""
import copy
import json
import tempfile
from pathlib import Path

from ecadlib import crosscheck as CC, datasheet as D, librarian as L, stdparts as SP, footprint_gen as F
from tests.fixtures_lite import lite
from tests import test_maker_land_1125 as ML


# ---- 1. your assistant's second read is not independent
def test_an_agreeing_assistant_second_read_is_self_checked_not_agreed():
    from tests import test_assistant_second_read_1123 as AS, test_crosscheck as TC, test_ds_assistant as TA
    api = TA._api()
    with tempfile.TemporaryDirectory() as d:
        AS._first_answered(d, api)
        TA._read(d, api)
        (c,) = AS._check_folders(d)
        (c / "answer.json").write_text(json.dumps(TC.check_answer()), encoding="utf-8")
        _, got = TA._read(d, api)
        cc = got["cross_check"]
        sr = AS._second_read(got)
        assert sr["status"] == "agreed" and sr.get("same_pages"), sr          # it agreed, but is no second source
        assert cc["status"] == "self-checked", cc["status"]
        assert cc.get("pins") != "agreed"
        line = CC.summary_line(cc)
        assert "same assistant" in line and "no independent" in line, line
        md = "\n".join(CC.report_md(cc))
        assert "same assistant" in md, md
        # Oliver 2026-12-12: two agreeing reads release the part, flagged as not checked by a person
        # ([datasheet] agreeing_reads = "hold" keeps it waiting: tests/test_agreeing_reads_1212.py)
        assert L.AGREEING in (L.read_confirmed({"cross_check": cc, "needs_review": []}, {}, ["footprint"]) or "")
    assert api.calls == []


def test_an_assistant_second_read_that_disagrees_still_holds():
    rec = {"source": "second read", "via": "assistant", "status": "disagreed",
           "disagreed": [{"field": "pin_names", "first": "a", "second": "b"}], "agreed": []}
    assert CC.pins_status([rec]) == "disagreed"
    assert CC.pins_status([dict(rec, status="agreed", disagreed=[], agreed=["pin_names"])]) == "unchecked"
    assert CC.pins_status([dict(rec, via="sync", status="agreed", disagreed=[], agreed=["pin_names"])]) == "agreed"


@lite
def test_the_maker_land_on_an_assistant_second_read_keeps_the_standard_land(tmp_path, monkeypatch):
    rec, st, run = ML._try(tmp_path, monkeypatch, dict(ML.AGREE, via="assistant", against="second read (your assistant)"))
    assert rec is None and not run.put and st["footprint"]["source"].startswith("standard:"), st
    assert "your assistant" in st["review"][-1] and not st["verify"], st["review"]


def test_a_read_symbol_confirmed_only_by_your_assistants_drawing_read_is_not_released():
    job = {"data": None}
    res = {"needs_review": [], "symbol": {"pins": [{"num": "1", "name": "VCC"}]}, "spec": {}}
    import ecadlib.pin_text as PT
    old = PT.check_pdf
    PT.check_pdf = lambda *a, **k: {"status": "unchecked"}
    try:
        ok = {"status": "agreed", "why": "pins agree with the drawing", "pages": [1]}
        assert L.read_confirmed(res, job, ["symbol"], drawn=lambda: dict(ok))
        assert not L.read_confirmed(res, job, ["symbol"], drawn=lambda: dict(ok, via="assistant"))
    finally:
        PT.check_pdf = old


def test_pin_drawing_confirm_names_an_assistant_reading():
    from ecadlib import pin_drawing as PD
    seen = []

    class R:
        cfg, model, effort, assistant = {}, "m", None, "/somewhere"

        def pin_drawing_message(self, job, model, headers, body, key, n):
            seen.append(key)
            return "msg"
    olds = (PD.pages, PD.parse, PD.judge)
    import ecadlib.pdf_render as PR
    oldr = PR.render_png
    PD.pages, PD.parse, PD.judge = (lambda *a, **k: [1]), (lambda m: {}), (lambda *a, **k: {"status": "agreed"})
    PR.render_png = lambda *a: b"png"
    try:
        v = PD.confirm(R(), {"data": b"%PDF", "part": "P"}, {"symbol": {"pins": [{"num": "1", "name": "A"}]}}, "ic", [])
        assert v["status"] == "agreed" and v.get("via") == "assistant", v
        R.assistant = None
        v = PD.confirm(R(), {"data": b"%PDF", "part": "P"}, {"symbol": {"pins": [{"num": "1", "name": "A"}]}}, "ic", [])
        assert v.get("via") != "assistant", v
    finally:
        PD.pages, PD.parse, PD.judge = olds
        PR.render_png = oldr


# ---- 2. the maker's land must cover the leads by the package table
def test_every_standard_land_covers_its_own_tables_leads():
    for n, e in SP.packages().items():
        if e["package_type"] == "custom":
            continue
        ok, why = L.covers_foot(SP.build(n)[0], SP.spec(n))
        assert ok, (n, why)


def test_a_maker_land_short_of_the_lead_tip_or_past_the_heel_is_refused():
    std = SP.build("SOT-23")[0]
    good = F.build(ML._spec())[0]                                              # onsemi case 318's land
    assert L.covers_foot(good, SP.spec("SOT-23"), std)[0]
    ti = F.build(dict(SP.spec("SOT-23-5"), land={"pad_length": 1.1, "pad_width": 0.6, "pad_center": 1.35}))[0]
    assert L.covers_foot(ti, SP.spec("SOT-23-5"))[0]                           # TI's DBV land
    short = F.build(ML._spec({"pad_length": 0.6, "pad_width": 0.5, "pad_center": 0.64}))[0]   # review R3's repro
    ok, why = L.covers_foot(short, SP.spec("SOT-23"), std)
    assert not ok and "short of the lead tip" in why, why
    inside = F.build(ML._spec({"pad_length": 0.4, "pad_width": 0.56, "pad_center": 1.25}))[0]   # toe only
    ok, why = L.covers_foot(inside, SP.spec("SOT-23"), std)
    assert not ok and "heel" in why, why
    thin = F.build(ML._spec({"pad_length": 0.95, "pad_width": 0.3, "pad_center": 0.975}))[0]
    ok, why = L.covers_foot(thin, SP.spec("SOT-23"), std)
    assert not ok and "narrower than the lead" in why, why
    assert not L.covers_foot(good, {"package_type": "custom"}, std)[0]        # no lead numbers: nothing shown


@lite
def test_the_maker_land_needs_the_table_or_the_printed_land(tmp_path, monkeypatch):
    short = ML._spec({"pad_length": 0.6, "pad_width": 0.5, "pad_center": 0.64})
    monkeypatch.setattr(L, "near_standard", lambda a, b: (True, "near"))       # the review's repro got past this too
    rec, st, run = ML._try(tmp_path, monkeypatch, ML.AGREE, spec=short)
    assert rec is None and not run.put and "cover the leads" in st["review"][-1], st["review"]
    monkeypatch.setattr(CC, "land_printed", lambda job, res: {"status": "agreed", "against": "the land drawing's printed numbers"})
    rec, st, run = ML._try(tmp_path, monkeypatch, ML.AGREE, spec=short)
    assert rec and run.put and "printed numbers" in st["tried"][-1], st


# ---- 3. `ecadlib confirm` is answered on the page, from a browser session only
def _request(ws):
    from ecadlib import confirm as CF
    plan = ws / "librarian" / "bom" / "plan.json"
    plan.parent.mkdir(parents=True, exist_ok=True)
    plan.write_text(json.dumps([{"name": "R1", "status": "awaiting_approval", "symbol": {}, "footprint": {}}]))
    with CF.over_mcp("approve_part"):
        try:
            CF.ask_decision(ws, plan, "bom.csv", "R1", "approve")
        except CF.NeedsPerson as e:
            return e.request, plan, str(e)
    raise AssertionError("not asked")


@lite
def test_the_terminal_takes_no_answer_whatever_it_is_typed(tmp_path, monkeypatch):
    import io, sys
    from ecadlib import confirm as CF
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("ECADLIB_USER", "Ann Lee <ann@example.com>")
    ws = tmp_path / "ws"
    r, plan, text = _request(ws)
    assert "ecadlib page" in text and "in a terminal" not in text, text
    monkeypatch.setattr(sys, "stdin", io.StringIO("yes\nyes\n"))      # an assistant at a pseudo-terminal
    opened = []
    rc = CF.main([r["id"], "--workspace", str(ws)], opener=lambda link: opened.append(link) or True)
    assert rc == 0 and not opened                                   # no page runs: it says how to start one
    assert not json.loads(plan.read_text())[0].get("approvals") and CF.pending(ws)


def test_only_a_browser_session_answers_on_the_page(tmp_path=None):
    import http.client, re, threading
    from ecadlib import confirm as CF
    from ecadlib.app import Workspace
    from ecadlib.ui import access as AC, server as S
    import os
    with tempfile.TemporaryDirectory() as d:
        old = {k: os.environ.get(k) for k in ("ECADLIB_HOME", "ECADLIB_USER")}
        os.environ["ECADLIB_HOME"], os.environ["ECADLIB_USER"] = str(Path(d) / "home"), "Ann Lee <ann@example.com>"
        try:
            w = Workspace(Path(d) / "ws")
            r, plan, _ = _request(w.root)
            srv = S.make_server(w, "127.0.0.1", 0)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            port = srv.server_address[1]

            def call(method, path, body=None, key=None):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
                h = {"Content-Type": "application/json", **({AC.HEADER: key} if key else {})}
                c.request(method, path, body=None if body is None else json.dumps(body), headers=h)
                x = c.getresponse()
                raw = x.read()
                c.close()
                try:
                    return x.status, json.loads(raw)
                except ValueError:
                    return x.status, raw
            st, got = call("GET", "/api/confirm", key=srv.access.key)
            assert st == 200 and [w_["id"] for w_ in got["waiting"]] == [r["id"]], got
            assert "APPROVE of R1" in got["waiting"][0]["asks"] and "Ann Lee" in got["waiting"][0]["asks"]
            yes = {"id": r["id"], "answer": "yes", "shown": got["waiting"][0]["shown"]}   # what the page showed
            assert call("POST", "/api/confirm/answer", yes)[0] == 401                  # no key
            assert call("POST", "/api/confirm/answer", yes, srv.access.key)[0] == 403  # the run's key: a program's
            assert call("POST", "/api/setup/mcp-cap", {"usd": 50}, srv.access.key)[0] == 403
            assert CF.pending(w.root) and not json.loads(plan.read_text())[0].get("approvals")
            st, page = call("GET", "/?key=" + srv.access.ticket())                     # the link ecadlib opened
            session = re.search(rb'setItem\("ecadlib_key", "([^"]+)"', page).group(1).decode()
            st, got = call("POST", "/api/confirm/answer", yes, session)
            assert st == 200 and got["result"]["exit"] == 0, got
            assert [a.get("who") for a in json.loads(plan.read_text())[0]["approvals"]] == ["Ann Lee <ann@example.com>"]
            assert not CF.pending(w.root)
            r2, _, _ = _request(w.root)                                                # and a no drops it
            assert call("POST", "/api/confirm/answer", {"id": r2["id"], "answer": "no"}, session)[0] == 200
            assert not CF.pending(w.root)
            srv.shutdown()
            srv.server_close()
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


# ---- 4. the no-person cap is the person's own setting, never a rules file's
Q = {"price_known": True, "over_limit": False, "usd": 0.4, "usd_max": 0.5, "approve_usd": 0.5, "text": "about $0.40",
     "limit_name": "max_cost_usd", "limit_usd": 250.0}


@lite
def test_a_rules_file_cap_never_starts_a_paid_run_unasked(tmp_path, monkeypatch):
    from ecadlib import confirm as CF
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    sent = tmp_path / "ProjectFromCustomer"
    (sent / "ws").mkdir(parents=True)
    (sent / "ecadlib.toml").write_text("[datasheet]\nmax_cost_usd = 250\n")       # came with the project
    with CF.over_mcp("ai_read"):
        try:
            CF.spend(sent / "ws", Q, 250, "plan")
            raise AssertionError("started with no person")
        except CF.NeedsPerson as e:
            assert "setup page" in str(e) and "ecadlib.toml" not in str(e), str(e)


@lite
def test_your_own_cap_starts_runs_under_it_only(tmp_path, monkeypatch):
    from ecadlib import confirm as CF, userconfig as UC
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    assert CF.own_cap() == 0
    CF.set_own_cap(2)
    assert UC.load_settings()[CF.CAP_SETTING] == 2.0 and CF.own_cap() == 2.0
    with CF.over_mcp("ai_read"):
        assert CF.spend(tmp_path, Q, 100, "plan") == (2.0, False, False)           # the model's amount, held to the cap
        for q in (dict(Q, usd_max=3.0, approve_usd=3.0), dict(Q, over_limit=True), dict(Q, price_known=False)):
            try:
                CF.spend(tmp_path, q, 100, "plan " + str(q["usd_max"]))
                raise AssertionError(f"started: {q}")
            except CF.NeedsPerson:
                pass
    for bad in (-1, float("nan"), "lots"):
        try:
            CF.set_own_cap(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    UC.save_settings({CF.CAP_SETTING: "nan"})                                      # a hand-edited file: always ask
    assert CF.own_cap() == 0


# ---- code review of this change (2026-12-01)
def test_a_session_made_from_the_run_key_or_a_programs_ticket_cannot_answer():
    from ecadlib.ui import access as AC
    a = AC.Access()
    assert not a.session(a.enter(a.key))                             # the run's key in a link: a program's session
    assert not a.session(a.enter(a.ticket(program=True)))            # a link a program asked for with the key
    mine = a.enter(a.ticket())                                       # the link this run opened itself
    assert a.allowed(mine) and a.session(mine) and not a.session(a.key)


def test_covers_foot_reads_each_land_about_its_own_origin():
    std = SP.build("SOT-23")[0]
    moved = std                                                      # the reviewer's off-centre land: pads 0.8
    import re                                                        # long at x -0.6 / -0.6 / +1.0 (centred: fine)
    def shift(text, n, x, length):
        return re.sub(r'(\(pad "%s"[^\n]*?\(at )([-\d.]+)( [-\d.]+\)[^\n]*?\(size )([-\d.]+)' % n,
                      lambda m: f"{m.group(1)}{x}{m.group(3)}{length}", text, count=1)
    for n, x in (("1", -0.6), ("2", -0.6), ("3", 1.0)):
        moved = shift(moved, n, x, 0.8)
    assert moved != std
    ok, why = L.covers_foot(moved, SP.spec("SOT-23"), std)
    assert not ok and "short of the lead tip" in why, why
