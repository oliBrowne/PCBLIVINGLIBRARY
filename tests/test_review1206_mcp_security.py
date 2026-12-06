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
    assert land() == ("ready", "standard:Resistor_SMD:R_0603_1608Metric")
    err, text = _call(ws, "approve_footprint", spec=_spec(ws, "R_1206_3216Metric", "R_0603_1608Metric"))
    assert err and "standard package table" in text, text
    err, text = _call(ws, "approve_footprint", spec=_spec(ws, "R_1206_3216Metric", "R_0603_Handmade"))
    assert err and "Not saved" in text, text
    req = _waiting(ws, "save_footprint")
    assert len(req) == 1
    lines = "\n".join(_shown(ws.root, req[0]["id"])["lines"])
    assert "RES-0603-10k (its footprint is of the same package, 0603; ready" in lines, lines   # who would take it
    assert not _call(ws, "librarian_run", bom=bom, refresh_all=True)[0]
    assert land() == ("ready", "standard:Resistor_SMD:R_0603_1608Metric")   # still the standard land, still released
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
    try:
        import requests
        from urllib3.util import parse_url
    except ImportError:
        return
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
