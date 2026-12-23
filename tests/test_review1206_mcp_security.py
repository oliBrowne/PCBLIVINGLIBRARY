"""Findings of the 2026-12-06 full code review, MCP and security side (r4_mcp_reads, r5_security, r6 C7).
Plain functions, no pytest needed: python3 -m tests.run_all test_review1206_mcp_security"""
import http.client, json, os, re, threading, time
from pathlib import Path

from ecadlib import confirm as CF, datasheet as D, ds_assistant as DA, stdparts as SP
from tests.fixtures_lite import lite
from tests.test_security1123_approvals import ANN, _answer, _call, _demo

Q = {"price_known": True, "over_limit": False, "usd": 0.4, "usd_max": 0.5, "approve_usd": 0.5, "text": "about $0.40",
     "limit_name": "max_cost_usd", "limit_usd": 250.0}


def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("ECADLIB_USER", ANN)


def _spec(ws, like, name):
    return dict(ws.example_specs()[like], name=name)


def _waiting(ws, kind):
    return [r for r in CF.pending(ws.root) if r["kind"] == kind]


def _tool(ws, tool, **args):
    """_call for a tool that itself takes a "name"."""
    from ecadlib import mcp_server as M
    r = M.handle(ws, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}})["result"]
    t = r["content"][0]["text"]
    try:
        return r["isError"], json.loads(t)
    except ValueError:
        return r["isError"], t


def _shown(root, rid):
    from ecadlib.ui import server as S
    return next(w for w in S.confirm_list(root)["waiting"] if w["id"] == rid)


# ------------------------------------------------------------------ M1 / r4 F1: a footprint saved over MCP
@lite
def test_approve_footprint_over_mcp_saves_nothing_and_asks_the_person(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws, bom, _ = _demo(tmp_path)
    spec = _spec(ws, "R_1206_3216Metric", "R_Shunt_ACME_WSL")
    before = sorted(p.name for p in ws.gen_dir.iterdir())
    err, text = _call(ws, "approve_footprint", spec=spec)
    assert err and "Not saved" in text and "ecadlib page" in text, text
    assert sorted(p.name for p in ws.gen_dir.iterdir()) == before          # nothing was written by the call
    assert not (ws.models / "PcbLib" / "R_Shunt_ACME_WSL.PcbLib").exists()
    reqs = _waiting(ws, "save_footprint")
    assert len(reqs) == 1 and reqs[0]["tool"] == "approve_footprint" and reqs[0]["show"]["name"] == "R_Shunt_ACME_WSL"
    shown = _shown(ws.root, reqs[0]["id"])
    text = "\n".join(shown["lines"])
    assert "R_Shunt_ACME_WSL" in text and "2 pads" in text and "land span 4.05 mm" in text and "body 3.2 x 1.6 mm" in text, text
    assert "no footprint of that name yet" in text and "ahead of KiCad's library" in text, text
    assert "save the footprint R_Shunt_ACME_WSL" in shown["asks"] and "Ann Lee" in shown["asks"] and not shown["reason"]
    err, _ = _call(ws, "approve_footprint", spec=spec)                     # asked again: the same request, still nothing
    assert err and [r["id"] for r in _waiting(ws, "save_footprint")] == [reqs[0]["id"]]
    assert _answer(ws.root, reqs[0]["id"], "yes", ANN) == 0                # the person's yes on the page saves it
    assert (ws.gen_dir / "R_Shunt_ACME_WSL.kicad_mod").is_file() and (ws.models / "PcbLib" / "R_Shunt_ACME_WSL.PcbLib").is_file()
    assert not CF.pending(ws.root)
    err, got = _call(ws, "approve_footprint", spec=spec)                   # and the same call then has nothing to ask
    assert not err and got["path"].endswith("R_Shunt_ACME_WSL.kicad_mod") and "unchanged" in got["saved"], got
    err, text = _call(ws, "approve_footprint", spec=dict(spec, body_length={"nom": 3.0, "tol": 0.1}))   # other numbers
    assert err and "already in the workspace library" in text and not CF.pending(ws.root), text
    err, text = _call(ws, "approve_footprint", spec=dict(spec, body_length={"nom": 3.0, "tol": 0.1}), overwrite=True)
    assert err and "Not saved" in text, text
    assert "REPLACES" in "\n".join(_shown(ws.root, _waiting(ws, "save_footprint")[0]["id"])["lines"])


@lite
def test_a_name_kicad_or_the_standard_table_has_is_refused_over_mcp(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws, bom, _ = _demo(tmp_path)
    only_kicad = next(n for n in sorted(SP.kicad_names()) if n not in SP.packages())
    for name, where in (("R_0603_1608Metric", "standard package table"), ("r_0603_1608metric", "standard package table"),
                        (only_kicad, "KiCad's library")):
        err, text = _call(ws, "approve_footprint", spec=_spec(ws, "R_1206_3216Metric", name), overwrite=True)
        assert err and "not saved" in text and where in text and "name of its own" in text, (name, text)
    assert not CF.pending(ws.root) and not list(ws.gen_dir.glob("*0603*"))  # refused outright: nobody is asked
    # the person's own route (the page's footprint generator, the command line) is as it was
    got = ws.approve_footprint(_spec(ws, "R_0603_1608Metric", "R_0603_1608Metric"))
    assert (ws.root / got["path"]).is_file()


@lite
def test_the_librarian_keeps_the_standard_land_while_the_request_waits(tmp_path, monkeypatch):
    """The reviewer's s4: a 1206 land saved under names the 0603 resistor's BOM line would take."""
    from ecadlib import mcp_server as M
    from ecadlib.app import Workspace
    from tests import test_datasheet_batch as TB
    _home(tmp_path, monkeypatch)
    ws = Workspace(tmp_path / "ws", [], providers=["digikey"], offline=True)
    ws.mcp_options = M.Options(confine=True)
    bom = str(ws.save_upload("bom.csv", TB.BOM2.encode()))

    def land():
        it = next(i for i in ws._plan(bom)[2] if i["name"] == "RES-0603-10k")
        return it["status"], it["source"]["footprint"]
    assert not _call(ws, "librarian_run", bom=bom)[0]
    first = land()         # (held since #352: offline, only the BOM names its package; the land is what matters here)
    assert first[1] == "standard:Resistor_SMD:R_0603_1608Metric", first
    err, text = _call(ws, "approve_footprint", spec=_spec(ws, "R_1206_3216Metric", "R_0603_1608Metric"))
    assert err and "standard package table" in text, text
    err, text = _call(ws, "approve_footprint", spec=_spec(ws, "R_1206_3216Metric", "R_0603_Handmade"))
    assert err and "Not saved" in text, text
    req = _waiting(ws, "save_footprint")
    assert len(req) == 1
    lines = "\n".join(_shown(ws.root, req[0]["id"])["lines"])
    assert "RES-0603-10k" not in lines, lines              # its line names the standard land: it keeps that one
    assert not _call(ws, "librarian_run", bom=bom, refresh_all=True)[0]
    assert land() == first                                 # still the standard land, and the status it had
    assert len(_waiting(ws, "save_footprint")) == 1 and not list(ws.gen_dir.glob("*.kicad_mod"))


@lite
def test_preview_symbol_save_over_mcp_asks_the_person(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws, bom, _ = _demo(tmp_path)
    pins = [{"num": "1", "name": "VCC"}, {"num": "2", "name": "GND"}, {"num": "3", "name": "OUT"}]
    err, got = _tool(ws, "preview_symbol", pins=pins, name="ACME_REG3")
    assert not err and got["pins"] == 3 and "file" not in got and not CF.pending(ws.root), got   # a preview asks nothing
    f = ws.models / "SchLib" / "ACME_REG3.SchLib"
    err, text = _tool(ws, "preview_symbol", pins=pins, name="ACME_REG3", save=True)
    assert err and "Not saved" in text and not f.exists(), text
    req = _waiting(ws, "save_symbol")
    assert len(req) == 1 and req[0]["show"]["facts"]["pins"] == 3
    shown = _shown(ws.root, req[0]["id"])
    assert "save the symbol ACME_REG3" in shown["asks"] and any("3 pins" in x for x in shown["lines"]), shown
    assert _answer(ws.root, req[0]["id"], "yes", ANN) == 0 and f.is_file()
    err, text = _tool(ws, "preview_symbol", pins=pins, name="ACME_REG3", save=True)     # there now: no second request
    assert err and "already in the workspace" in text and not CF.pending(ws.root), text


@lite
def test_a_save_request_that_would_build_another_footprint_is_not_saved(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws, bom, _ = _demo(tmp_path)
    _call(ws, "approve_footprint", spec=_spec(ws, "R_1206_3216Metric", "R_Shunt_ACME_WSL"))
    r = _waiting(ws, "save_footprint")[0]
    f = ws.root / CF.REQUESTS / f"{r['id']}.json"
    big = _spec(ws, "SOIC-16_3.9x9.9mm_P1.27mm", "R_Shunt_ACME_WSL")
    f.write_text(json.dumps(dict(r, key=dict(r["key"], spec=big), show=dict(r["show"], spec=big))))   # facts say 2 pads
    try:
        CF.grant(ws.root, r["id"], ANN, log=lambda *a: None)
        raise AssertionError("saved a footprint other than the one shown")
    except ValueError as e:
        assert "would not build the footprint it shows" in str(e), e
    assert not (ws.gen_dir / "R_Shunt_ACME_WSL.kicad_mod").exists()


# ------------------------------------------------------------------ S2 / r4 F3: a yes is for the part as it was asked
def _plan(ws, status="held"):
    plan = Path(ws) / "librarian" / "bom" / "plan.json"
    plan.parent.mkdir(parents=True, exist_ok=True)
    plan.write_text(json.dumps([{"name": n, "status": status, "description": "as asked", "symbol": {}, "footprint": {},
                                 "hold_reasons": ["verify: check me"]} for n in ("U1", "U2")]))
    return plan


def _rebuild(plan, name="U1"):
    items = json.loads(plan.read_text())
    next(i for i in items if i["name"] == name)["description"] = "built again from other numbers"
    plan.write_text(json.dumps(items))


def _ask(fn, *a, tool="release_check"):
    with CF.over_mcp(tool):
        try:
            fn(*a)
        except CF.NeedsPerson as e:
            return e.request
    return None


@lite
def test_a_release_request_is_refused_once_its_part_was_rebuilt(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    plan = _plan(ws)
    r = _ask(CF.ask_release, ws, plan, "bom.csv", ["U1"])
    assert set(r["key"]["stamps"]) == {"U1"} and r["key"]["stamps"]["U1"].startswith("v2:")
    assert not CF.changed(r) and "changed since" not in "\n".join(CF.describe(r, ws))
    _rebuild(plan, "U2")                                   # another part of the plan: nothing to this request
    assert not CF.changed(CF.pending(ws)[0])
    _rebuild(plan)
    assert CF.changed(r) == ["U1"] and "U1 changed since this was asked" in "\n".join(CF.describe(r, ws))
    try:
        CF.grant(ws, r["id"], ANN, "compared with the drawing yesterday", log=lambda *a: None)
        raise AssertionError("released a part rebuilt after the question")
    except ValueError as e:
        assert "changed since this was asked" in str(e), e
    assert json.loads(plan.read_text())[0]["status"] == "held" and not CF.pending(ws)
    again = _ask(CF.ask_release, ws, plan, "bom.csv", ["U1"])          # asked again: a new request, for the part as it is
    assert again["id"] != r["id"] and [x["id"] for x in CF.pending(ws)] == [again["id"]]


@lite
def test_asking_again_after_a_rebuild_replaces_the_stale_request(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    plan = _plan(ws)
    r = _ask(CF.ask_release, ws, plan, "bom.csv", ["U1"])
    assert _ask(CF.ask_release, ws, plan, "bom.csv", ["U1"])["id"] == r["id"]       # unchanged: the same request
    _rebuild(plan)
    r2 = _ask(CF.ask_release, ws, plan, "bom.csv", ["U1"])
    assert r2["id"] != r["id"] and [x["id"] for x in CF.pending(ws)] == [r2["id"]]


@lite
def test_a_sign_off_request_is_for_the_part_as_it_was(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    plan = _plan(ws, "awaiting_approval")
    r = _ask(CF.ask_decision, ws, plan, "bom.csv", "U1", "approve", tool="approve_part")
    _rebuild(plan)
    try:
        CF.grant(ws, r["id"], ANN, log=lambda *a: None)
        raise AssertionError("signed off a part rebuilt after the question")
    except ValueError as e:
        assert "changed since this was asked" in str(e), e
    assert not json.loads(plan.read_text())[0].get("approvals")
    r = _ask(CF.ask_decision, ws, plan, "bom.csv", "U1", "approve", tool="approve_part")   # an unchanged part: recorded
    assert CF.grant(ws, r["id"], ANN, log=lambda *a: None)["result"]["exit"] == 0
    assert [a["who"] for a in json.loads(plan.read_text())[0]["approvals"]] == [ANN]


@lite
def test_a_held_export_ok_is_not_one_for_a_rebuilt_part(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    plan = _plan(ws)
    held = lambda: _ask(CF.held_export, ws, plan, "bom.csv", "export_parts", ["U1", "U2"], tool="export_parts")
    r = held()
    CF.grant(ws, r["id"], ANN, log=lambda *a: None)
    _rebuild(plan)
    r2 = held()                                            # the OK was for what U1 was: asked again
    assert r2 is not None and r2["id"] != r["id"]
    _rebuild(plan, "U2")
    try:
        CF.grant(ws, r2["id"], ANN, log=lambda *a: None)
        raise AssertionError("OK given for a part rebuilt after the question")
    except ValueError as e:
        assert "U2 changed since this was asked" in str(e), e
    r3 = held()
    CF.grant(ws, r3["id"], ANN, log=lambda *a: None)
    assert held() is None and held() is not None           # unchanged parts: the OK lets one call run, once


@lite
def test_a_request_of_an_older_ecadlib_without_stamps_is_asked_again(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    plan = _plan(ws)
    key = {"plan": str(plan), "parts": ["U1"]}
    with CF.over_mcp("release_check"):
        r = CF.request(ws, "release_anyway", key, dict(key, bom="bom.csv"))
    try:
        CF.grant(ws, r["id"], ANN, "ok", log=lambda *a: None)
        raise AssertionError("released on a request not bound to the part")
    except ValueError as e:
        assert "changed since this was asked" in str(e), e


# ------------------------------------------------------------------ S1 / r5 S1: the answer is for what the page showed
@lite
def test_a_request_swapped_under_the_button_is_refused(tmp_path, monkeypatch):
    from ecadlib.ui import server as S
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    with CF.over_mcp("ai_read"):
        try:
            CF.spend(ws, Q, 0.5, "plan")
        except CF.NeedsPerson as e:
            r = e.request
    page = _shown(ws, r["id"])
    assert "$0.50" in page["asks"] and re.fullmatch(r"[0-9a-f]{64}", page["shown"]), page
    f = ws / CF.REQUESTS / f"{r['id']}.json"
    f.write_text(json.dumps(dict(r, show=dict(r["show"], approve_usd=5000.0, over_limit=True, text="at most $5,000"))))
    for body in ({"id": r["id"], "answer": "yes", "shown": page["shown"]}, {"id": r["id"], "answer": "yes"},
                 {"id": r["id"], "answer": "yes", "shown": "0" * 64}):
        try:
            S.confirm_answer(ws, body)
            raise AssertionError(f"granted what the page never showed: {body}")
        except ValueError as e:
            assert "not what the page showed" in str(e) or "which request text" in str(e), e
    assert not CF.grants_dir().exists() or not list(CF.grants_dir().glob("*.json"))
    f.write_text(json.dumps(r))                             # the request as it was shown: the click works
    got = S.confirm_answer(ws, {"id": r["id"], "answer": "yes", "shown": page["shown"]})
    assert got["result"]["approved_usd"] == 0.5 and not CF.pending(ws), got


@lite
def test_the_shown_hash_covers_the_hold_reasons_as_they_are(tmp_path, monkeypatch):
    from ecadlib.ui import server as S
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    plan = _plan(ws)
    r = _ask(CF.ask_release, ws, plan, "bom.csv", ["U1"])
    page = _shown(ws, r["id"])
    items = json.loads(plan.read_text())
    items[0]["hold_reasons"] = ["verify: check me", "verify: pad 3 is not in the pin table"]   # held for more now
    plan.write_text(json.dumps(items))
    try:
        S.confirm_answer(ws, {"id": r["id"], "answer": "yes", "reason": "checked", "shown": page["shown"]})
        raise AssertionError("released on reasons the page never showed")
    except ValueError as e:
        assert "not what the page showed" in str(e), e
    assert json.loads(plan.read_text())[0]["status"] == "held" and CF.pending(ws)


@lite
def test_a_grant_is_bound_to_the_requests_own_key_and_this_workspace(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    with CF.over_mcp("ai_read"):
        try:
            CF.spend(ws, Q, 0.5, "plan")
        except CF.NeedsPerson as e:
            r = e.request
    f = ws / CF.REQUESTS / f"{r['id']}.json"
    other = CF._digest("spend", {"tool": "datasheet_batch", "what": "another plan"})
    f.write_text(json.dumps(dict(r, digest=other, workspace=str(tmp_path / "elsewhere"))))   # the file's own claims
    CF.grant(ws, r["id"], ANN, log=lambda *a: None)
    g = json.loads(next(CF.grants_dir().glob("*.json")).read_text())
    assert g["digest"] == CF._digest("spend", r["key"]) != other and g["workspace"] == str(ws.resolve()), g
    with CF.over_mcp("ai_read"):                            # a file that shows one tool and binds another
        try:
            CF.spend(ws, dict(Q, usd_max=0.7, approve_usd=0.7), 0.7, "plan 2")
        except CF.NeedsPerson as e:
            r = e.request
    f = ws / CF.REQUESTS / f"{r['id']}.json"
    f.write_text(json.dumps(dict(r, key={"tool": "datasheet_batch", "what": "another plan"})))
    try:
        CF.grant(ws, r["id"], ANN, log=lambda *a: None)
        raise AssertionError("granted for another tool than the one shown")
    except ValueError as e:
        assert "shows one thing and asks for another" in str(e), e


# ------------------------------------------------------------------ S6 / r5 S4, and S1 over HTTP
def test_the_page_is_told_whether_it_may_answer_and_sends_back_what_it_showed():
    import tempfile
    from ecadlib.app import Workspace
    from ecadlib.ui import access as AC, server as S
    with tempfile.TemporaryDirectory() as d:
        old = {k: os.environ.get(k) for k in ("ECADLIB_HOME", "ECADLIB_USER")}
        os.environ["ECADLIB_HOME"], os.environ["ECADLIB_USER"] = str(Path(d) / "home"), ANN
        try:
            w = Workspace(Path(d) / "ws")
            plan = _plan(w.root, "awaiting_approval")
            r = _ask(CF.ask_decision, w.root, plan, "bom.csv", "U1", "approve", tool="approve_part")
            srv = S.make_server(w, "127.0.0.1", 0)
            threading.Thread(target=srv.serve_forever, daemon=True).start()

            def call(method, path, body=None, key=None):
                c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
                c.request(method, path, body=None if body is None else json.dumps(body),
                          headers={"Content-Type": "application/json", **({AC.HEADER: key} if key else {})})
                x = c.getresponse()
                raw = x.read()
                c.close()
                try:
                    return x.status, json.loads(raw)
                except ValueError:
                    return x.status, raw
            st, got = call("GET", "/api/confirm", key=srv.access.key)                  # a program's page (the menu)
            assert st == 200 and got["can_answer"] is False and "Open ecadlib" in got["how"], got
            st, page = call("GET", "/?key=" + srv.access.ticket(program=True))         # a second `ecadlib start`
            prog = re.search(rb'setItem\("ecadlib_key", "([^"]+)"', page).group(1).decode()
            st, got = call("GET", "/api/confirm", key=prog)
            assert got["can_answer"] is False and "stop it and run `ecadlib start`" in got["how"], got
            st, no = call("POST", "/api/confirm/answer", {"id": r["id"], "answer": "yes", "shown": got["waiting"][0]["shown"]}, prog)
            assert st == 403 and no["error"] == got["how"], no                         # who may answer is as it was
            st, page = call("GET", "/?key=" + srv.access.ticket())                     # the link ecadlib opened
            session = re.search(rb'setItem\("ecadlib_key", "([^"]+)"', page).group(1).decode()
            st, got = call("GET", "/api/confirm", key=session)
            assert got["can_answer"] is True and "how" not in got, got
            yes = {"id": r["id"], "answer": "yes"}
            assert call("POST", "/api/confirm/answer", yes, session)[0] == 400         # no hash of what was shown
            st, done = call("POST", "/api/confirm/answer", dict(yes, shown=got["waiting"][0]["shown"]), session)
            assert st == 200 and done["result"]["exit"] == 0, done
            srv.shutdown()
            srv.server_close()
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
    html = (Path(S.__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
    assert "d.can_answer === false" in html and "shown: b.dataset.shown" in html


# ------------------------------------------------------------------ S3 / r5 S2: a link read as two servers
LOCAL = ["127.0.0.1", "169.254.169.254", "localhost", "[::1]", "0.0.0.0", "metadata.google.internal", "192.168.1.1"]
FORMS = ["http://{l}\\@{p}/a.pdf", "http://{l}\\\\@{p}/a.pdf", "http://{l}:80\\@{p}/a.pdf", "http://{l}\t@{p}/a.pdf",
         "http://{l} @{p}/a.pdf", "http://{p}\\.{l}/a.pdf", "http://{l}\\{p}/a.pdf", "HTTP://{l}\\@{p}/a.pdf",
         "http:\\\\{l}\\@{p}/a.pdf", "http://{l}\\@{p}:80/a.pdf", "http://{l}\\@@{p}/a.pdf", "http://{p}@{l}/a.pdf",
         "http://{p}:80@{l}/a.pdf", "http://{l}\\@{p}/../cgi-bin/admin/x.pdf", " http://{l}\\@{p}/a.pdf"]


def test_a_link_two_programs_read_as_two_servers_is_not_downloaded():
    for l in LOCAL:
        for f in FORMS:
            url = f.format(l=l, p="datasheets.example.com")
            assert D.unsafe_download(url, public=True, resolve=False), url
            assert D.unsafe_download(url, public=False, resolve=False), url
    why = D.unsafe_download("http://127.0.0.1:8080\\@datasheets.example.com/x.pdf", resolve=False)
    assert "cannot be read for certain" in why, why
    for url in ("http://\uff11\uff12\uff17.0.0.1/x.pdf", "http://user:pw@datasheets.example.com/x.pdf",
                "http://datasheets.example.com\x00.evil.example/x.pdf", "http://data sheets.example.com/x.pdf"):
        assert D.unsafe_download(url, resolve=False), url    # full-width digits (127.0.0.1 once normalised), user@ ...
    import requests
    from urllib3.util import parse_url
    for l in LOCAL:                                         # and what is let through is one server to the HTTP client
        for f in FORMS + ["http://{l}#@{p}/a.pdf", "http://{l}?@{p}/a.pdf", "http://{l}/@{p}/a.pdf", "http://{l};@{p}/a.pdf",
                          "http://{l}%2f@{p}/a.pdf", "http://{l}%5c@{p}/a.pdf", "http://{p}%40{l}/a.pdf"]:
            url = f.format(l=l, p="datasheets.example.com")
            if D.unsafe_download(url, public=True, resolve=False) is None:
                host = (parse_url(requests.Request("GET", url).prepare().url).host or "").strip("[]").lower()
                assert host == "datasheets.example.com", (url, host)


def test_a_page_link_and_a_redirect_written_that_way_are_refused_too():
    page = (b'<html><body><a href="http://192.168.1.1\\@datasheets.example.com/../cgi-bin/admin/ACME1234-datasheet.pdf">'
            b'Datasheet (PDF)</a></body></html>')
    link = D.pdf_link(page, "https://www.maker.example/products/ACME1234", docs=True, part="ACME1234")
    assert link and D.unsafe_download(link, public=True, resolve=False)
    assert D.redirect_refused("https://www.maker.example/ds", "http://127.0.0.1:80\\@datasheets.example.com/x.pdf", public=False)
    assert D.redirect_refused("https://www.maker.example/ds", "/files/x.pdf", public=True) is None


def test_ordinary_datasheet_links_are_still_downloaded():
    for url in ("https://www.ti.com/lit/ds/symlink/tlv700.pdf", "http://datasheets.example.com/a.pdf",
                "https://datasheets.example.com:8443/files/My Part Datasheet.pdf",       # a blank in the path
                "https://datasheets.example.com/files\\rev2\\part.pdf",                  # a backslash in the path
                "https://datasheets.example.com/get?file=x.pdf&mail=a@b.example#page=2",  # an @ after the path began
                "HTTPS://Datasheets.Example.com/a.pdf", "https://datasheets.example.com./a.pdf",
                "  https://datasheets.example.com/a.pdf", "http://192.168.10.20/intranet/ds.pdf",
                "http://[2001:db8::1]/ds.pdf"):
        assert D.unsafe_download(url, public=False, resolve=False) is None, url
    assert D.unsafe_download("http://192.168.10.20/ds.pdf", public=True, resolve=False)   # (a search's link: as before)


# ------------------------------------------------------------------ S4 / r4 F2: a page range far past the read
def test_a_huge_page_range_is_cut_to_the_reads_pages_before_it_is_built():
    t = time.monotonic()
    assert DA.page_list("1-99999999999", 3) == [1, 2, 3]
    assert DA.page_list("99999999999-1", 3) == [1, 2, 3]
    assert DA.page_list("5,2-999999999999999999", 3) == [2, 3]
    assert DA.page_list("7-9999999999", 3) == [] and DA.page_list("0-0", 3) == []
    assert DA.page_list("1-2,6", 6) == [1, 2, 6] and DA.page_list([2, "4-5"], 9) == [2, 4, 5]   # ordinary ranges
    assert time.monotonic() - t < 2


# ------------------------------------------------------------------ S7 / r4 F5: a cache key from a request folder
@lite
def test_a_cache_key_that_is_not_a_plain_file_name_touches_nothing(tmp_path):
    cache = D.ResultCache(tmp_path / "ws" / "cache")
    victim = tmp_path / "outside" / "victim.json"
    victim.parent.mkdir()
    victim.write_text('{"message": {"keep": "me"}}')
    for key in ("../../../outside/victim", str(victim.with_suffix("")), "a/b", "..", "", "x\\..\\y", None, 5):
        assert cache.forget(key) is False and cache.get(key) is None, key
        for put in (cache.put, cache.put_rejected):
            try:
                put(key, {"message": {}})
                raise AssertionError(f"written under {key!r}")
            except ValueError:
                pass
    assert json.loads(victim.read_text()) == {"message": {"keep": "me"}}
    key = D.ResultCache.key("0123456789abcdef0123", "claude-opus-4.5/x", "P", "SOT-23", [1, 2], "high")
    assert D.ResultCache.plain_key(key) and D.ResultCache.plain_key("check-" + key)
    cache.put(key, {"message": {"ok": 1}})
    assert cache.get(key)["message"] == {"ok": 1} and cache.forget(key) is True and cache.get(key) is None


@lite
def test_a_replaced_answer_whose_job_names_a_file_elsewhere_deletes_nothing(tmp_path):
    base, victim = tmp_path / "ws" / "requests", tmp_path / "outside" / "victim.json"
    (base / "X").mkdir(parents=True)
    victim.parent.mkdir()
    victim.write_text("{}")
    (base / "X" / "job.json").write_text(json.dumps({"key": "../../../outside/victim", "name": "X"}))
    (base / "X" / DA.REPLACED).write_text("")
    assert DA.forget_replaced(base, D.ResultCache(tmp_path / "ws" / "cache")) == set()
    assert victim.is_file()


# ------------------------------------------------------------------ S8 / r4 F6: --no-auth and a page on a local port
@lite
def test_no_auth_http_refuses_a_page_and_a_post_that_is_not_json(tmp_path, monkeypatch):
    from ecadlib import mcp_http as H
    from ecadlib.app import Workspace
    _home(tmp_path, monkeypatch)
    ws = Workspace(tmp_path / "ws", offline=True)
    msg = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                      "params": {"name": "upload_bom", "arguments": {"filename": "csrf.csv", "content": "a,b\n1,2\n"}}})

    def post(srv, headers):
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
        c.request("POST", "/mcp", body=msg, headers=headers)
        x = c.getresponse()
        x.read()
        c.close()
        return x.status
    uploads = lambda: sorted(p.name for p in (ws.root / "uploads").rglob("*.csv"))
    srv = H.make_server(ws, "127.0.0.1", 0, token=None, origins=("http://localhost:5173",), quiet=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        js = {"Content-Type": "application/json"}
        assert post(srv, {"Content-Type": "text/plain", "Origin": "http://localhost:3000"}) in (403, 415)   # the reviewer's case
        assert post(srv, dict(js, Origin="http://localhost:3000")) == 403       # a page on another local port
        assert post(srv, dict(js, Origin="http://127.0.0.1:8080")) == 403
        assert post(srv, {"Content-Type": "text/plain"}) == 415 and post(srv, {}) == 415
        assert post(srv, {"Content-Type": "application/x-www-form-urlencoded"}) == 415
        assert uploads() == []
        assert post(srv, js) == 200 and uploads() == ["csrf.csv"]               # an MCP client: no Origin, JSON
        assert post(srv, {"Content-Type": "application/json; charset=utf-8", "Origin": "http://localhost:5173"}) == 200
    finally:
        srv.shutdown()
        srv.server_close()
    srv = H.make_server(ws, "127.0.0.1", 0, token="t0ken", quiet=True)          # with a token: JSON only, too
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert post(srv, {"Content-Type": "text/plain", "Authorization": "Bearer t0ken"}) == 415
        assert post(srv, {"Content-Type": "application/json", "Authorization": "Bearer t0ken"}) == 200
    finally:
        srv.shutdown()
        srv.server_close()


@lite
def test_a_refused_post_is_answered_before_its_connection_closes(tmp_path, monkeypatch):
    """Windows CI, 2026-12-23: the refusal went out, the connection closed with the body unread, and the client got
    "connection aborted" in place of the 403. A body sent after the headers must meet no reset; one that never comes
    must not hold the server."""
    import socket
    import time
    from ecadlib import mcp_http as H
    from ecadlib.app import Workspace
    _home(tmp_path, monkeypatch)
    srv = H.make_server(Workspace(tmp_path / "ws", offline=True), "127.0.0.1", 0, token=None, quiet=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    head = (b"POST /mcp HTTP/1.1\r\nHost: 127.0.0.1\r\nOrigin: http://localhost:3000\r\n"
            b"Content-Type: application/json\r\nContent-Length: 2000\r\n\r\n")

    def answer(send_body):
        with socket.create_connection(srv.server_address, timeout=30) as s:
            s.sendall(head)
            time.sleep(0.2)                                 # the refusal is out by now
            if send_body:
                s.sendall(b"x" * 1000)
                time.sleep(0.1)
                s.sendall(b"x" * 1000)
                time.sleep(0.1)
                assert s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR) == 0, "the connection was reset"
            got = b""
            while more := s.recv(4096):
                got += more
            return got
    try:
        assert b" 403 " in answer(True).split(b"\r\n")[0]
        start = time.monotonic()
        assert b" 403 " in answer(False).split(b"\r\n")[0] and time.monotonic() - start < 15
    finally:
        srv.shutdown()
        srv.server_close()


# ------------------------------------------------------------------ S9 / r5 S5: a comment that starts with "--"
@lite
def test_a_sign_off_comment_role_or_part_starting_with_dashes_is_only_text(tmp_path, monkeypatch):
    from ecadlib.ui import server as S
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    plan = ws / "librarian" / "bom" / "plan.json"
    plan.parent.mkdir(parents=True)
    plan.write_text(json.dumps([{"name": n, "status": "awaiting_approval", "symbol": {}, "footprint": {}}
                                for n in ("U1", "--all", "U3")]))
    for part, comment in (("U1", "--user=Mallory <m@evil.example>"), ("--all", "--json"), ("U3", "-m")):
        r = _ask(CF.ask_decision, ws, plan, "bom.csv", part, "approve", "", comment, tool="approve_part")
        got = S.confirm_answer(ws, {"id": r["id"], "answer": "yes", "shown": _shown(ws, r["id"])["shown"]})
        assert got["result"]["exit"] == 0, got
    items = {i["name"]: i for i in json.loads(plan.read_text())}
    assert [(a["who"], a["comment"]) for a in items["U1"]["approvals"]] == [(ANN, "--user=Mallory <m@evil.example>")]
    assert [(a["who"], a["comment"]) for a in items["--all"]["approvals"]] == [(ANN, "--json")]   # that part only
    assert len(items["U3"]["approvals"]) == 1 and not CF.pending(ws)


@lite
def test_a_command_exit_inside_the_answer_is_still_an_answer(tmp_path, monkeypatch):
    from ecadlib import approvals as AP
    from ecadlib.ui import server as S
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    plan = _plan(ws, "awaiting_approval")
    r = _ask(CF.ask_decision, ws, plan, "bom.csv", "U1", "approve", tool="approve_part")
    seen = _shown(ws, r["id"])["shown"]

    def busy(argv):
        raise SystemExit("another ecadlib command is changing this plan right now; decide again in a minute")
    monkeypatch.setattr(AP, "main", busy)
    try:
        S.confirm_answer(ws, {"id": r["id"], "answer": "yes", "shown": seen})
        raise AssertionError("no answer")
    except ValueError as e:                                 # (the page shows it; SystemExit ended the request thread)
        assert "decide again in a minute" in str(e), e
    assert CF.pending(ws)


# ------------------------------------------------------------------ r6 C7: a request file of another shape
@lite
def test_a_request_file_whose_show_or_key_is_not_an_object_is_skipped(tmp_path, monkeypatch):
    import contextlib, io
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    plan = _plan(ws, "awaiting_approval")
    r = _ask(CF.ask_decision, ws, plan, "bom.csv", "U1", "approve", tool="approve_part")
    for rid, bad in (("AAAAAA", {"show": 5}), ("BBBBBB", {"show": "x"}), ("CCCCCC", {"key": [1]}), ("DDDDDD", {"key": None}),
                     ("EEEEEE", {"show": True})):
        (ws / CF.REQUESTS / f"{rid}.json").write_text(json.dumps(dict(r, id=rid, **bad)))
    assert [x["id"] for x in CF.pending(ws)] == [r["id"]]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert CF.main(["--workspace", str(ws)]) == 0       # the list still works
    assert r["id"] in out.getvalue() and "AAAAAA" not in out.getvalue()


# ------------------------------------------------------------------ r5 S3: said plainly
def test_the_docs_say_what_the_page_confirm_does_not_stop():
    doc = (Path(__file__).parent.parent / "docs" / "mcp.md").read_text(encoding="utf-8")
    for text in (CF.__doc__, doc):
        flat = " ".join(text.split())
        assert "only MCP" in flat and "shell" in flat, flat[:200]


# ================================================================== second round: the code review of these fixes
BOMX = ("U7,1,OPAMP1,SOIC-8,ACME,OPAMP1,,Op amp SOIC-8,\nU8,1,OPAMP2,,ACME,OPAMP2,,Op amp SOIC-8,\n"
        "R9,1,1k,0603,ACME,RC0603-1K,,Resistor 1k 0603,\nR10,1,2k,,ACME,RC0603-2K,,Resistor 2k 0603,\n")


def _bom_ws(tmp_path, monkeypatch, libs=()):
    from ecadlib import mcp_server as M
    from ecadlib.app import Workspace
    from tests import test_datasheet_batch as TB
    _home(tmp_path, monkeypatch)
    ws = Workspace(tmp_path / "ws", list(libs), providers=["digikey"], offline=True)
    ws.mcp_options = M.Options(confine=True)
    return ws, str(ws.save_upload("bom.csv", (TB.BOM2 + BOMX).encode()))


def _lands(ws, bom):
    return {i["name"]: (i["status"], i["source"].get("footprint")) for i in ws._plan(bom)[2]}


def _page(ws, name):
    r = next(x for x in _waiting(ws, "save_footprint") if x["show"]["name"] == name)
    return r, _shown(ws.root, r["id"])


def _listed(shown):
    return sorted(x.strip()[2:].split(" (")[0] for x in shown["lines"] if x.strip().startswith("- "))


# ------------------------------------------------------------------ 1: who would take the footprint, as it is now
@lite
def test_the_page_lists_who_takes_the_footprint_as_the_plans_are_when_it_is_shown(tmp_path, monkeypatch):
    """The reviewer's m2 B and m4: asked before any plan exists the page said no part would take it, for good; and a
    line with no footprint name that takes it by its package (OPAMP2) was not listed."""
    ws, bom = _bom_ws(tmp_path, monkeypatch)
    err, text = _call(ws, "approve_footprint", spec=_spec(ws, "R_1206_3216Metric", "R_0603_ACME"))
    assert err and "Not saved" in text, text
    r, before = _page(ws, "R_0603_ACME")
    assert "lines" not in r["show"]["facts"], r["show"]["facts"]           # no list is frozen into the request
    assert not _listed(before) and any("as they are now" in x for x in before["lines"]), before["lines"]
    assert not _call(ws, "librarian_run", bom=bom)[0]
    _, after = _page(ws, "R_0603_ACME")
    assert _listed(after) == ["RES-0603-1k", "RES-0603-2k"], after["lines"]   # not the 10k: its line names the standard land
    assert after["shown"] != before["shown"]                                # so a yes to the old page is refused
    try:
        CF.grant(ws.root, r["id"], ANN, seen=before["shown"], ws=ws, log=lambda *a: None)
        raise AssertionError("a yes to the page without the parts was carried out")
    except ValueError as e:
        assert "not what the page showed" in str(e), e
    soic = dict(_spec(ws, "SOIC-8_3.9x4.9mm_P1.27mm", "ACME_SOIC-8"), pitch=1.0)
    assert _call(ws, "approve_footprint", spec=soic)[0]
    r2, page = _page(ws, "ACME_SOIC-8")
    assert _listed(page) == ["OPAMP1", "OPAMP2"], page["lines"]             # OPAMP2 names no footprint: by its package
    text = "\n".join(page["lines"])
    assert "OPAMP2 (its BOM line names no library footprint and has the package SOIC8; held" in text, text
    assert "may take it too" in text and "ahead of KiCad's library" in text, text
    # the list is what happens: after the person's yes to both, exactly the listed parts have the workspace footprint
    assert _answer(ws.root, r["id"], "yes", ANN) == 0 and _answer(ws.root, r2["id"], "yes", ANN) == 0
    assert not _call(ws, "librarian_run", bom=bom, refresh_all=True)[0]
    took = sorted(n for n, (_, src) in _lands(ws, bom).items() if str(src).startswith("local:ecadlib:"))
    assert took == ["OPAMP1", "OPAMP2", "RES-0603-1k", "RES-0603-2k"], _lands(ws, bom)


@lite
def test_the_page_names_a_part_whose_line_names_the_footprint(tmp_path, monkeypatch):
    from tests import test_datasheet_batch as TB
    ws, _ = _bom_ws(tmp_path, monkeypatch)
    bom = str(ws.save_upload("named.csv", (TB.BOM2 + "R11,1,5m,R_Shunt_ACME_WSL,ACME,WSL-5M,,Shunt 5 mOhm,\n").encode()))
    assert not _call(ws, "librarian_run", bom=bom)[0]
    assert _call(ws, "approve_footprint", spec=_spec(ws, "R_1206_3216Metric", "R_Shunt_ACME_WSL"))[0]
    _, page = _page(ws, "R_Shunt_ACME_WSL")
    assert any("RES-5m (its BOM line names this footprint; held" in x for x in page["lines"]), page["lines"]


# ------------------------------------------------------------------ 2: the land a line names exactly is kept
@lite
def test_a_workspace_footprint_of_another_name_never_replaces_the_land_a_line_names(tmp_path, monkeypatch):
    """The reviewer's m4: R_0603_ACME with a 1206's dimensions, saved on the person's yes, was then built for the
    line that names R_0603_1608Metric, and the part released on it."""
    ws, bom = _bom_ws(tmp_path, monkeypatch)
    assert not _call(ws, "librarian_run", bom=bom)[0]
    before = _lands(ws, bom)
    assert before["RES-0603-10k"][1] == "standard:Resistor_SMD:R_0603_1608Metric", before
    ws.approve_footprint(_spec(ws, "R_1206_3216Metric", "R_0603_ACME"))    # (the person's own save: the same files)
    ws.approve_footprint(dict(_spec(ws, "SOIC-8_3.9x4.9mm_P1.27mm", "ACME_SOIC-8"), pitch=1.0))
    assert not _call(ws, "librarian_run", bom=bom, refresh_all=True)[0]
    after = _lands(ws, bom)
    assert after["RES-0603-10k"] == before["RES-0603-10k"], after          # names R_0603_1608Metric: land and status kept
    assert after["TPS1234DSGR"] == before["TPS1234DSGR"], after            # names SOIC-8_3.9x4.9mm_P1.27mm: kept
    assert after["LED-RED-0603"] == before["LED-RED-0603"], after
    assert after["RES-0603-2k"][1] == "local:ecadlib:R_0603_ACME", after   # names no land: the workspace's, as before
    assert after["RES-0603-1k"][1] == "local:ecadlib:R_0603_ACME", after   # "0603" is a package, not a land
    assert after["OPAMP2"][1] == "local:ecadlib:ACME_SOIC-8", after


@lite
def test_a_workspace_footprint_still_wins_by_its_own_name_and_a_lib_library_keeps_its_place(tmp_path, monkeypatch):
    from ecadlib import bom_triage as T
    from ecadlib.kicad_index import KiCadIndex
    mod = "(footprint \"X\" (layer \"F.Cu\"))"
    for lib, name in (("ws/footprints/ecadlib.pretty", "R_0603_ACME"), ("ws/footprints/ecadlib.pretty", "R_0603_1608Metric"),
                      ("house/House.pretty", "R_0603_House")):
        (tmp_path / lib).mkdir(parents=True, exist_ok=True)
        (tmp_path / lib / f"{name}.kicad_mod").write_text(mod)
    own, house = str(tmp_path / "ws" / "footprints"), str(tmp_path / "house")
    line = lambda fp: {"designator": "R1", "footprint": fp, "description": "Resistor 10k 0603", "value": "10k"}
    assert T.trusted_land("Resistor_SMD:R_0603_1608Metric") == "R_0603_1608Metric" and T.trusted_land("r_0603_1608metric")
    assert not T.trusted_land("0603") and not T.trusted_land("") and not T.trusted_land("R_0603_ACME")
    ix = KiCadIndex([own], generated=[own])
    assert ix.generated == {"ecadlib:R_0603_ACME", "ecadlib:R_0603_1608Metric"}
    assert T.local_footprint(ix, line("R_0603_ACME"), "0603") == ("ecadlib:R_0603_ACME", None)          # by its name
    assert T.local_footprint(ix, line("R_0603_1608Metric"), "0603") == ("ecadlib:R_0603_1608Metric", None)   # the person's
    (tmp_path / "ws/footprints/ecadlib.pretty/R_0603_1608Metric.kicad_mod").unlink()                    # own replacement
    ix = KiCadIndex([own], generated=[own])
    assert T.local_footprint(ix, line("R_0603_1608Metric"), "0603") == (None, None)       # the trusted land is built
    assert T.local_footprint(ix, line("Resistor_SMD:R_0603_1608Metric"), "0603") == (None, None)
    assert T.local_footprint(ix, line(""), "0603") == (None, "ecadlib:R_0603_ACME")
    assert T.local_footprint(ix, line("0603"), "0603") == (None, "ecadlib:R_0603_ACME")
    assert T.local_footprint(ix, line("R_0603_Unknown"), "0603") == (None, "ecadlib:R_0603_ACME")   # no trusted land
    # a library the person gave with --lib is theirs: by package it is taken as before, whatever the line names
    lib = KiCadIndex([house])
    assert lib.generated == set()
    assert T.local_footprint(lib, line("R_0603_1608Metric"), "0603") == (None, "House:R_0603_House")
    both = KiCadIndex([house, own], generated=[own])
    assert T.local_footprint(both, line("R_0603_1608Metric"), "0603") == (None, "House:R_0603_House")
    assert KiCadIndex([own]).generated == set()           # (the same folder given as --lib on the command line: a --lib)


# ------------------------------------------------------------------ 3: C7, a show whose values are of another type
@lite
def test_a_request_whose_show_has_values_of_another_type_does_not_stop_the_others(tmp_path, monkeypatch):
    import contextlib, io
    from ecadlib.ui import server as S
    _home(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    plan = _plan(ws, "awaiting_approval")
    r = _ask(CF.ask_decision, ws, plan, "bom.csv", "U1", "approve", tool="approve_part")
    now, p = r["asked_at"], str(plan)
    bad = [("AAAAA2", "release_anyway", {"plan": p, "parts": [1]}), ("AAAAA3", "release_anyway", {"plan": p, "parts": 5}),
           ("AAAAA4", "export_held", {"plan": p, "parts": [1, None, {"a": 1}], "tool": "export_parts"}),
           ("AAAAA5", "export_held", {"plan": p, "parts": 7}), ("AAAAA6", "approve_part", {"plan": 5, "part": None, "decision": ["x"]}),
           ("AAAAA7", "save_footprint", {"name": None, "facts": {"span": 3, "body": "x", "warnings": 4}}),
           ("AAAAA8", "save_symbol", {"name": None, "facts": {"problems": 3}, "pins": 5}),
           ("AAAAA9", "footprint_edit", {"plan": 1, "edit": "rename", "value": 5}),
           ("BBBBB2", "footprint_edit", {"plan": 1, "edit": "same-net", "value": [1]}), ("BBBBB3", "spend", {"text": 5, "what": []})]
    for rid, kind, show in bad:
        (ws / CF.REQUESTS / f"{rid}.json").write_text(json.dumps({"id": rid, "kind": kind, "key": dict(show), "show": show,
                                                                   "asked_at": now, "tool": "t"}))
    got = S.confirm_list(ws)                               # /api/confirm: was a 400 for every waiting request
    ids = [w["id"] for w in got["waiting"]]
    assert r["id"] in ids and "AAAAA3" not in ids and "AAAAA5" not in ids, ids      # the unreadable ones are left out
    for w in got["waiting"]:
        assert all(isinstance(x, str) for x in w["lines"]) and isinstance(w["asks"], str), w
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert CF.main(["--workspace", str(ws)]) == 0      # `ecadlib confirm`: was a traceback
    assert r["id"] in out.getvalue() and "AAAAA3" not in out.getvalue(), out.getvalue()
    for rid, _, _ in bad:                                  # and a yes to one of them is an answer, never a crash
        try:
            CF.grant(ws, rid, ANN, reason="x", seen="0" * 64, log=lambda *a: None)
            raise AssertionError(f"{rid} was carried out")
        except ValueError:
            pass
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert CF.main(["AAAAA3", "--workspace", str(ws)]) == 2


# ------------------------------------------------------------------ 4: a host name outside ASCII
def test_a_datasheet_link_with_a_host_name_outside_ascii_is_downloaded_as_before():
    for url in ("https://www.würth-elektronik.de/datasheet/744043100.pdf", "https://WWW.Würth-Elektronik.com/x.pdf",
                "https://www.xn--wrth-elektronik-zvb.de/datasheet/744043100.pdf", "https://www.микрон.рф/ds/1.pdf",
                "https://www.村田.jp/ds.pdf", "https://www.würth-elektronik.de:8443/a b.pdf",
                "https://katalog.we-online.de/pbs/datasheet/Würth_744043100.pdf"):
        assert D.unsafe_download(url, public=True, resolve=False) is None, url
    seen = []
    orig, D._resolve = D._resolve, lambda host: seen.append(host) or ["127.0.0.1"]
    try:                                                   # looked up, and judged, under the name the request is sent to
        assert D.unsafe_download("https://www.würth-elektronik.de/x.pdf")
    finally:
        D._resolve = orig
    assert seen == ["www.xn--wrth-elektronik-zvb.de"], seen
    for url in ("http://１２７.0.0.1/x.pdf", "http://ｌocalhost/x.pdf", "http://127。0。0。1/x.pdf",
                "http://ⓛocalhost/x.pdf", "http://würth\\@datasheets.example.com/x.pdf", "http://user:pw@würth.de/x.pdf",
                "http://​würth.de/x.pdf", "http://www.wür th.de/x.pdf", "http://a..ü.de/x.pdf",
                "http://" + "ü" * 70 + ".de/x.pdf", "http://straße.de/x.pdf"):
        assert D.unsafe_download(url, public=False, resolve=False), url   # an address or another name once encoded, a
    # host that cannot be encoded, or one two encoders read as two names (straße.de: strasse.de or xn--strae-oqa.de)


def test_the_changelog_says_a_link_with_a_user_part_is_refused():
    log = " ".join((Path(__file__).parent.parent / "CHANGELOG.md").read_text(encoding="utf-8").split("## [0.4.1]")[0].split())
    assert "user:password@" in log and "würth" in log.lower(), "the userinfo refusal and the IDNA host are not in the changelog"


# ------------------------------------------------------------------ 5: a save request made by hand, at the grant
@lite
def test_a_hand_made_save_request_is_checked_again_at_the_yes(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws, bom, _ = _demo(tmp_path)
    assert _call(ws, "approve_footprint", spec=_spec(ws, "R_0402_1005Metric", "MYPART"))[0]
    r = _waiting(ws, "save_footprint")[0]
    f = ws.root / CF.REQUESTS / f"{r['id']}.json"
    for name in ("R_0603_1608Metric", "r_0603_1608metric"):               # a name the standard table has
        spec = dict(r["key"]["spec"], name=name)
        f.write_text(json.dumps(dict(r, key=dict(r["key"], name=name, spec=spec), show=dict(r["show"], name=name, spec=spec))))
        page = _shown(ws.root, r["id"])
        try:
            CF.grant(ws.root, r["id"], ANN, seen=page["shown"], ws=ws, log=lambda *a: None)
            raise AssertionError("a footprint was saved over MCP under a name the standard table has")
        except ValueError as e:
            assert "standard package table already has a footprint named" in str(e), e
        assert not list(ws.gen_dir.glob("[Rr]_0603_1608*"))
    spec = dict(r["key"]["spec"], name="OTHERNAME")                        # the name shown is not the one saved
    f.write_text(json.dumps(dict(r, key=dict(r["key"], spec=spec), show=dict(r["show"], spec=spec))))
    try:
        CF.grant(ws.root, r["id"], ANN, seen=_shown(ws.root, r["id"])["shown"], ws=ws, log=lambda *a: None)
        raise AssertionError("saved under another name than the one shown")
    except ValueError as e:
        assert "another name" in str(e), e
    assert not list(ws.gen_dir.glob("OTHERNAME*")) and not list(ws.gen_dir.glob("MYPART*"))
    f.write_text(json.dumps(r))                                            # the request as asked is still saved
    assert _answer(ws.root, r["id"], "yes", ANN) == 0 and (ws.gen_dir / "MYPART.kicad_mod").is_file()


PINS = [{"num": "1", "name": "VCC", "type": "power"}, {"num": "2", "name": "GND", "type": "power"},
        {"num": "3", "name": "OUT", "type": "output"}]


@lite
def test_a_symbol_request_whose_counts_are_not_its_pins_is_not_saved(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws, bom, _ = _demo(tmp_path)
    assert _tool(ws, "preview_symbol", pins=PINS, name="ACME_REG3", save=True)[0]
    r = _waiting(ws, "save_symbol")[0]
    f, sch = ws.root / CF.REQUESTS / f"{r['id']}.json", ws.models / "SchLib" / "ACME_REG3.SchLib"
    more = PINS + [{"num": str(n), "name": f"IO{n}", "type": "io"} for n in range(4, 9)]
    f.write_text(json.dumps(dict(r, key=dict(r["key"], pins=more), show=dict(r["show"], pins=more))))   # facts: 3 pins
    page = _shown(ws.root, r["id"])
    assert any(x.strip().startswith("8 pins") for x in page["lines"]), page["lines"]   # the page counts the pins itself
    try:
        CF.grant(ws.root, r["id"], ANN, seen=page["shown"], ws=ws, log=lambda *a: None)
        raise AssertionError("saved a symbol other than the one the request's facts name")
    except ValueError as e:
        assert "would not build the symbol it shows" in str(e), e
    assert not sch.exists()
    for pins in ("pins.csv", 5, [1, 2]):                                  # pins that are no list of pins
        f.write_text(json.dumps(dict(r, key=dict(r["key"], pins=pins), show=dict(r["show"], pins=pins))))
        try:
            CF.grant(ws.root, r["id"], ANN, ws=ws, log=lambda *a: None)
            raise AssertionError(f"saved a symbol from pins {pins!r}")
        except ValueError:
            pass
    assert not sch.exists()


# ------------------------------------------------------------------ 6: the symbol's pins on the page
@lite
def test_the_symbol_request_shows_its_pins(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    ws, bom, _ = _demo(tmp_path)
    assert _tool(ws, "preview_symbol", pins=PINS, name="ACME_REG3", save=True)[0]
    r = _waiting(ws, "save_symbol")[0]
    page = _shown(ws.root, r["id"])
    text = "\n".join(page["lines"])
    assert "3 pins in 1 part" in text and "pin 1: VCC (power)" in text and "pin 3: OUT (output)" in text, text
    f = ws.root / CF.REQUESTS / f"{r['id']}.json"
    swapped = [dict(PINS[0], name="GND"), dict(PINS[1], name="VCC"), PINS[2]]      # two pin names swapped in the file
    f.write_text(json.dumps(dict(r, key=dict(r["key"], pins=swapped), show=dict(r["show"], pins=swapped))))
    again = _shown(ws.root, r["id"])
    assert "pin 1: GND (power)" in "\n".join(again["lines"]) and again["shown"] != page["shown"]
    try:
        CF.grant(ws.root, r["id"], ANN, seen=page["shown"], ws=ws, log=lambda *a: None)
        raise AssertionError("a yes to the first pin list saved another")
    except ValueError as e:
        assert "not what the page showed" in str(e), e
    f.write_text(json.dumps(r))
    assert _answer(ws.root, r["id"], "yes", ANN) == 0 and (ws.models / "SchLib" / "ACME_REG3.SchLib").is_file()
    big = [{"num": str(n), "name": f"P{n}", "type": "io"} for n in range(1, 201)]   # a long list is cut, and says so
    assert _tool(ws, "preview_symbol", pins=big, name="ACME_BIG", save=True)[0]
    lines = _shown(ws.root, _waiting(ws, "save_symbol")[0]["id"])["lines"]
    assert any("and 100 more" in x for x in lines) and sum("pin " in x and ": P" in x for x in lines) == 100, lines[:8]
