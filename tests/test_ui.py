"""Offline tests for the front ends: Workspace actions, the web UI server, the MCP server and the CLI.
Run:  python3 -m tests.test_ui"""
import contextlib, http.client, io, json, os, re, subprocess, sys, tempfile, threading, time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

from ecadlib import mcp_server as M
from ecadlib.app import Workspace
from ecadlib.ui.server import make_handler

SPEC = lambda n: json.loads(Path(f"ecadlib/package_specs/{n}.json").read_text())
ALTIUM_DEFAULT = ('"Comment","Description","Designator","Footprint","LibRef","Quantity"\n'
                  '"10k","Resistor","R1, R2","RESC1608X55N","Res1","2"\n'
                  '"CH340C","USB UART","U1","SOIC-16","CH340C","1"\n')
KICAD_DNP = ('"Reference","Value","Footprint","Qty","DNP","MPN"\n'
             '"C1,C2","100n","Capacitor_SMD:C_0402_1005Metric","2","","CL05B104KO5NNNC"\n'
             '"J1","Conn","Connector:Foo","1","DNP",""\n')


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


def expect(exc, fn, *a, contains=""):
    try:
        quiet(fn, *a)
    except exc as e:
        assert contains in str(e), (contains, str(e))
        return
    raise AssertionError(f"{fn.__name__} did not raise {exc.__name__}")


def test_workspace_flow():
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(d, ["examples/kicad_lib"], providers=["digikey"])
        rel = ws.save_upload("../my bom.csv", Path("examples/sample_bom.csv").read_bytes())
        assert re.fullmatch(r"uploads/\d{8}-\d{6}-[0-9a-f]{6}/my_bom\.csv", rel), rel
        seen = []
        t = quiet(ws.triage, rel, progress=lambda a, b, lab: seen.append((a, b)))
        assert len(t["rows"]) == 14 and sum(t["counts"].values()) == 14 and t["bom"] == rel, t["counts"]
        assert seen[0] == (0, 14) and seen[-1] == (14, 14) and [r["line"] for r in t["rows"]] == list(range(1, 15))
        before = t["counts"].get("in_library", 0)

        pv = ws.preview_footprint(SPEC("R_0603_1608Metric"))
        assert pv["svg"].startswith("<svg") and len(pv["report"]["pads"]) == 2 and pv["exists"] is False
        r = ws.approve_footprint(SPEC("R_0603_1608Metric"))
        assert r["files"] == ["footprints/ecadlib.pretty/R_0603_1608Metric.kicad_mod",
                              "altium_models/PcbLib/R_0603_1608Metric.PcbLib"] and not r["warnings"], r
        assert (Path(d) / r["files"][1]).read_bytes()[:8] == bytes.fromhex("D0CF11E0A1B11AE1")   # OLE2 compound file
        expect(FileExistsError, ws.approve_footprint, SPEC("R_0603_1608Metric"), contains="already in the workspace")
        ws.approve_footprint(SPEC("R_0603_1608Metric"), None, True)                              # overwrite allowed
        assert ws.preview_footprint(SPEC("R_0603_1608Metric"))["exists"] is True
        ws.approve_footprint(SPEC("C_0402_1005Metric"))
        assert quiet(ws.triage, rel)["counts"].get("in_library", 0) > before    # approved footprints found on re-check

        # no librarian plan for this BOM: nothing in it is checked, so nothing leaves the workspace (round 3, R-FX-3;
        # review 2026-12-21, SEC-22)
        for step in (ws.build_altium_models, ws.altium365_plan, ws.export_dblib, lambda b: ws.altium365_push(b, "")):
            expect(ValueError, step, rel, contains="the librarian has not run for it")
        quiet(ws.librarian_run, rel, ["standard"], offline=True)
        m = quiet(ws.build_altium_models, rel)
        assert {"Resistor", "Capacitor"} <= set(m["symbols"]) and "R_0603_1608Metric" in m["footprints"], m
        p = ws.altium365_plan(rel)
        ready = {i["name"] for i in p["items"] if i["status"] == "ready"}
        assert {"RES-0603-10k", "CAP-0402-100nF"} <= ready and p["total"] == 14, ready
        dry = ws.altium365_push(rel, "", dry_run=True)
        assert {x["action"] for x in dry["results"]} == {"release", "skip"} and (Path(d) / dry["report"]).exists()
        env = os.environ.pop("NEXAR_TOKEN", None)
        try:
            # a real push goes only to the configured workspace ([altium365] workspace): none configured -> refused
            expect(ValueError, ws.altium365_push, rel, "https://ws", False, contains="[altium365]")
            (Path(d) / "ecadlib.toml").write_text('[altium365]\nworkspace = "https://ws"\n', encoding="utf-8")
            expect(ValueError, ws.altium365_push, rel, "https://other", False, contains="not the Altium 365 workspace")
            expect(ValueError, ws.altium365_push, rel, "https://ws", False, contains="NEXAR_TOKEN")
            (Path(d) / "ecadlib.toml").unlink()
        finally:
            if env:
                os.environ["NEXAR_TOKEN"] = env
        info = ws.info()
        assert "R_0603_1608Metric" in info["altium_models"]["PcbLib"] and rel in info["boms"]


def test_workspace_bom_shapes_and_bad_files():
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(d, ["examples/kicad_lib", "out/footprints"], providers=["digikey"])
        t = quiet(ws.triage, ws.save_upload("altium.csv", ALTIUM_DEFAULT.encode()))
        assert [r["status"] for r in t["rows"]] == ["in_library", "in_library"], t["rows"]
        t = quiet(ws.triage, ws.save_upload("kicad.csv", KICAD_DNP.encode()))
        assert t["counts"].get("dnp (not fitted)") == 1, t["counts"]
        expect(ValueError, ws.save_upload, "empty.csv", b"", contains="is empty")
        bad = {"bin.csv": b"\x89PNG\r\n\x1a\n\x00\x00junk", "hdr.csv": b"Designator,MPN\n", "words.csv": b"hello world\n"}
        for name, data in bad.items():
            expect(ValueError, ws.triage, ws.save_upload(name, data))
        expect(ValueError, ws.inside, "../../etc/passwd", contains="outside workspace")
        expect(ValueError, ws.preview_footprint, {"package_type": "chip"}, contains="name")


def ui_cookie(srv):
    """The header of a page that has the server's key: what the page ecadlib opened sends with every request (the
    name is from when it was a cookie)."""
    from ecadlib.ui.access import HEADER
    return {HEADER: srv.RequestHandlerClass.access_.key}


class _Entered:
    """ui_browser(): open(link) as a browser does. A launcher's link (?key=...) is answered with a page that keeps
    a session key in the tab and goes on to the address without the key; later requests carry that key."""

    def __init__(self):
        import urllib.request
        self.o, self.key = urllib.request.build_opener(urllib.request.ProxyHandler({})), None   # never through a proxy

    def open(self, url, data=None, timeout=30):
        import re, urllib.parse, urllib.request
        from ecadlib.ui.access import HEADER
        r = self.o.open(urllib.request.Request(url, data=data, headers={HEADER: self.key} if self.key else {}), timeout=timeout)
        if "key=" in urllib.parse.urlsplit(url).query:
            m = re.search(rb'setItem\("ecadlib_key", "([^"]+)"\);[^\n]*\nlocation\.replace\("([^"]*)"', r.read())
            if m:
                self.key = m.group(1).decode()
                return self.open(urllib.parse.urljoin(url, m.group(2).decode()), timeout=timeout)
        return r


def ui_browser():
    return _Entered()


def serve(ws):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ws))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    key = ui_cookie(srv)                                    # as the page ecadlib opened (review 2026-11-23, 2.1)

    def call(method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        c.request(method, path, body=body if isinstance(body, (bytes, str, type(None))) else json.dumps(body),
                  headers={**key, **(headers or {})})
        r = c.getresponse()
        data = r.read()
        try:
            return r.status, json.loads(data)
        except ValueError:
            return r.status, data
    return srv, call


def wait_job(call, jid, timeout=30.0):
    end = time.time() + timeout                            # a slow Windows runner: 10 s was too tight
    while time.time() < end:
        st, j = call("GET", f"/api/job?id={jid}")
        assert st == 200, j
        if j["state"] != "running":
            return j
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_ui_server():
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(d, ["examples/kicad_lib"], providers=["digikey"])
        srv, call = serve(ws)
        try:
            st, page = call("GET", "/")
            assert st == 200 and b"<title>ecadlib</title>" in page
            # guards
            assert call("GET", "/api/info", headers={"Host": "evil.example:80"})[0] == 403       # DNS rebinding
            assert call("POST", "/api/triage", {}, {"Origin": "https://evil.example"})[0] == 403
            st, e = call("POST", "/api/triage", {"bom": str(Path("examples/sample_bom.csv").resolve())})
            assert st == 400 and "outside workspace" in e["error"], e
            assert call("POST", "/api/triage", "x", {"Content-Length": "-1"})[0] == 400
            assert call("POST", "/api/triage", "[1, 2]")[0] == 400                               # not a JSON object
            assert call("GET", "/api/file?path=../../etc/passwd")[0] == 400
            # upload with a non-ASCII name -> background job -> result
            st, j = call("POST", "/api/upload", Path("examples/sample_bom.csv").read_bytes(), {"X-Filename": quote("Stückliste rev B.csv")})
            assert st == 200 and "job" in j, j
            res = wait_job(call, j["job"])
            assert res["state"] == "done" and res["done"] == res["total"] == 14, res
            bom = res["result"]["bom"]
            assert bom.startswith("uploads/") and bom.endswith("/St_ckliste_rev_B.csv"), bom
            st, f = call("GET", "/api/file?path=" + quote(res["result"]["reports"][0]))
            assert st == 200 and f.startswith(b"# BOM triage")
            # a bad upload finishes as a job error, not a crash
            st, j = call("POST", "/api/upload", b"\x00\x01binary", {"X-Filename": "x.csv"})
            res = wait_job(call, j["job"])
            assert res["state"] == "error" and "binary" in res["error"], res
            assert call("POST", "/api/upload", b"", {"X-Filename": "e.csv"})[0] == 400
            # footprint approve, then 409 on a second approve, then overwrite
            body = {"spec": SPEC("SOIC-8_3.9x4.9mm_P1.27mm")}
            st, r = call("POST", "/api/footprint/approve", body)
            assert st == 200 and len(r["files"]) == 2, r
            assert call("POST", "/api/footprint/approve", body)[0] == 409
            assert call("POST", "/api/footprint/approve", dict(body, overwrite=True))[0] == 200
            st, e = call("POST", "/api/footprint/preview", {"spec": {"name": "x", "package_type": "qfn"}})
            assert st == 400 and e["error"], e
            # Altium actions: refused until the librarian has run, nothing is checked before that
            for path in ("altium/models", "altium365/plan", "altium365/push", "export/dblib"):
                st, e = call("POST", "/api/" + path, {"bom": bom})
                assert st == 400 and "the librarian has not run" in e["error"], (path, e)
            st, e = call("POST", "/api/export/kicad", {"bom": bom, "install": True})   # the same for KiCad
            assert st == 400 and "librarian" in e["error"], e
            quiet(ws.librarian_run, bom, ["standard"], offline=True)
            assert call("POST", "/api/altium/models", {"bom": bom})[0] == 200
            st, p = call("POST", "/api/altium365/plan", {"bom": bom})
            assert st == 200 and p["total"] == 14, p
            st, r = call("POST", "/api/altium365/push", {"bom": bom, "dry_run": True})
            assert st == 200 and r["dry_run"] is True, r
            for bad in (True, 5, ["https://w"]):             # a workspace that is not text: refused, never a crash
                st, e = call("POST", "/api/altium365/push", {"bom": bom, "workspace": bad})
                assert st == 400 and e["error"].startswith("workspace must be"), e
            st, e = call("POST", "/api/altium365/push", {"bom": bom, "workspace": "https://w", "dry_run": False})
            assert st == 400 and "[altium365]" in e["error"], e        # no workspace configured: a real push refused
            (Path(d) / "ecadlib.toml").write_text('[altium365]\nworkspace = "https://w"\n', encoding="utf-8")
            st, e = call("POST", "/api/altium365/push", {"bom": bom, "workspace": "https://w", "dry_run": False})
            assert st == 400 and ("NEXAR_TOKEN" in e["error"] or os.environ.get("NEXAR_TOKEN")), e
            (Path(d) / "ecadlib.toml").unlink()
            assert call("GET", "/api/job?id=nope")[0] == 404
        finally:
            srv.shutdown()


def test_mcp():
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(d, ["examples/kicad_lib"], providers=["digikey"])
        call = lambda i, name, args: M.handle(ws, {"jsonrpc": "2.0", "id": i, "method": "tools/call",
                                                    "params": {"name": name, "arguments": args}})
        names = [x["name"] for x in M.handle(ws, {"id": 1, "method": "tools/list"})["result"]["tools"]]
        assert {"triage_bom", "approve_footprint", "altium365_plan", "altium365_push", "build_altium_models"} <= set(names)
        bom = str(Path("examples/sample_bom.csv").resolve())
        r = json.loads(quiet(call, 2, "triage_bom", {"bom": bom, "summary_only": True})["result"]["content"][0]["text"])
        assert "rows" not in r and len(r["needs_work"]) == sum(v for k, v in r["counts"].items() if not k.startswith(("in_library", "dnp"))), r
        assert call(3, "preview_footprint", {"spec": SPEC("R_0603_1608Metric")})["result"]["isError"] is False
        # review 2026-12-06 (M1): over MCP a footprint is saved only on the person's yes, and never under a name
        # KiCad's library or the standard table has
        r = call(4, "approve_footprint", {"spec": SPEC("R_0603_1608Metric")})["result"]
        assert r["isError"] and "standard package table" in r["content"][0]["text"], r
        own = dict(SPEC("R_0603_1608Metric"), name="R_0603_Own")
        r = call(4, "approve_footprint", {"spec": own})["result"]
        assert r["isError"] and "Not saved" in r["content"][0]["text"] and not list(ws.gen_dir.glob("*.kicad_mod")), r
        ws.approve_footprint(own)                                    # the person saves it (the page, the command line)
        assert call(5, "approve_footprint", {"spec": own})["result"]["isError"] is False       # the same: nothing to do
        r = call(5, "approve_footprint", {"spec": dict(own, body_length={"nom": 1.7, "tol": 0.1})})["result"]
        assert r["isError"] and "already in the workspace" in r["content"][0]["text"], r
        r = call(6, "triage_bom", {})["result"]                     # missing argument: a tool error the model can fix
        assert r["isError"] and "missing argument(s): bom" in r["content"][0]["text"], r
        assert call(7, "rm_rf", {})["error"]["code"] == -32602                                      # unknown tool
        r = call(8, "altium365_push", {"bom": bom})["result"]              # nothing in it is checked yet
        assert r["isError"] and "the librarian has not run for it" in r["content"][0]["text"], r
        quiet(ws.librarian_run, bom, ["standard"], offline=True)
        r = call(8, "altium365_push", {"bom": bom})["result"]                                       # dry run by default
        assert r["isError"] is False and json.loads(r["content"][0]["text"])["dry_run"] is True, r
        assert M.handle(ws, {"method": "notifications/initialized"}) is None
        assert M.handle(ws, ["not", "an", "object"])["error"]["code"] == -32600
        r = M.handle(ws, {"id": 9, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}})
        assert r["result"]["protocolVersion"] == M.PROTOCOL, r


def test_mcp_stdio_and_cli():
    """The real entry points, as a client would start them."""
    with tempfile.TemporaryDirectory() as d:
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "triage_bom", "arguments": {
                    "bom": str(Path("examples/sample_bom.csv").resolve()), "summary_only": True}}}]
        p = subprocess.run([sys.executable, "-m", "ecadlib", "mcp", "--lib", "examples/kicad_lib", "--workspace", d,
                            "--providers", "digikey"], input="\n".join(map(json.dumps, msgs)) + "\nnot json\n",
                           capture_output=True, text=True, timeout=120)
        out = [json.loads(l) for l in p.stdout.splitlines()]                  # stdout must be pure JSON-RPC
        assert out[0]["id"] == 1 and len(out) == 3, out         # (the bad line is answered while the call runs)
        out.sort(key=lambda o: o.get("id") or 9)
        assert [o.get("id") for o in out] == [1, 2, None], out
        assert out[1]["result"]["isError"] is False and out[2]["error"]["code"] == -32700, out
    p = subprocess.run([sys.executable, "-m", "ecadlib", "--version"], capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout.startswith("ecadlib "), p
    p = subprocess.run([sys.executable, "-m", "ecadlib", "nope"], capture_output=True, text=True)
    assert p.returncode == 2 and "unknown command" in p.stderr, p
    p = subprocess.run([sys.executable, "-m", "ecadlib", "triage", "-h"], capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout.startswith("usage: ecadlib triage"), p


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
