"""notifications/cancelled: a client that gives up on a tools/call (its own timeout, the person pressed Esc) says so
with the call's id. The call's job stops at its next safe point (a librarian run between parts, as job_status cancel
does), the call sends no answer, and nothing else is touched: a cancel of job_status leaves the job it watches, an
unknown id is ignored, and over HTTP a cancel reaches only its own session's calls. Over stdio the cancel is read
while the call still runs. Run:
    python3 -m tests.run_all test_mcp_cancel"""
import http.client, io, json, os, tempfile, threading, time

from ecadlib import mcp_server as M, mcp_http as H
from ecadlib.app import Workspace


def _slow(real, started):
    def slow(ws_, name, args, progress=None):
        if name == "librarian_run":
            started.set()
            for i in range(500):                         # about 10 s unless stopped
                progress(i, 500, f"part {i}")
                time.sleep(0.02)
            return {"ready": 500, "held": 0}
        return real(ws_, name, args, progress)
    return slow


def _call(i, name, args):
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}


def _cancel(i):
    return {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": i, "reason": "timeout"}}


def _jobs_of(ws, tool):
    return [j for j in M._jobs(ws).jobs.values() if j.get("tool") == tool]


def _until(cond, secs=10):
    end = time.time() + secs
    while time.time() < end and not cond():
        time.sleep(0.02)
    return cond()


def test_cancel_stops_the_job_and_sends_no_answer():
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(d)
        ws.mcp_options = M.Options(wait=20)
        real, started = M.call_tool, threading.Event()
        M.call_tool = _slow(real, started)
        try:
            got = {}
            th = threading.Thread(target=lambda: got.update(r=M.handle(ws, _call(7, "librarian_run", {"bom": "b.csv"}))))
            t0 = time.time()
            th.start()
            assert started.wait(10)
            assert M.handle(ws, _cancel(8)) is None          # another id: nothing happens
            assert M.handle(ws, _cancel("7")) is None        # "7" is not 7 in JSON-RPC
            time.sleep(0.2)
            assert _jobs_of(ws, "librarian_run")[0]["state"] == "running"
            assert M.handle(ws, _cancel(7)) is None
            th.join(10)
            assert not th.is_alive() and got["r"] is None and time.time() - t0 < 8, got
            assert _until(lambda: _jobs_of(ws, "librarian_run")[0]["state"] == "cancelled")
            assert not ws._mcp_pending                       # nothing left tracked
            r = M.handle(ws, _call(9, "job_status", {}))["result"]
            assert not r["isError"], r
        finally:
            M.call_tool = real
            ws._mcp_jobs.wait(15)


def test_cancelling_job_status_leaves_the_job_running():
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(d)
        ws.mcp_options = M.Options(wait=0.1)
        real, started = M.call_tool, threading.Event()
        M.call_tool = _slow(real, started)
        try:
            job = json.loads(M.handle(ws, _call(1, "librarian_run", {"bom": "b.csv"}))["result"]["content"][0]["text"])
            assert job["state"] == "running", job
            got = {}
            th = threading.Thread(target=lambda: got.update(r=M.handle(
                ws, _call(2, "job_status", {"id": job["job"], "wait_seconds": 20}))))
            th.start()
            time.sleep(0.3)
            M.handle(ws, _cancel(1))                         # answered already: ignored
            M.handle(ws, _cancel(2))
            th.join(5)
            assert not th.is_alive() and got["r"] is None, got
            assert M._jobs(ws).get(job["job"])["state"] == "running"   # the job watched is not the call cancelled
            M._jobs(ws).cancel(job["job"])
        finally:
            M.call_tool = real
            ws._mcp_jobs.wait(15)


def test_stdio_reads_the_cancel_while_the_call_runs():
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(d)
        ws.mcp_options = M.Options(wait=20)
        real, started = M.call_tool, threading.Event()
        M.call_tool = _slow(real, started)
        r, w = os.pipe()
        inp, out = os.fdopen(r, "rb"), io.BytesIO()
        send = lambda m: (os.write(w, json.dumps(m).encode() + b"\n"))
        th = threading.Thread(target=M.serve, args=(ws, inp, out), daemon=True)
        try:
            th.start()
            send(_call(1, "librarian_run", {"bom": "b.csv"}))
            assert started.wait(10)
            send(_cancel(1))
            assert _until(lambda: _jobs_of(ws, "librarian_run")[0]["state"] == "cancelled", 8)
            send({"jsonrpc": "2.0", "id": 2, "method": "ping"})
            assert _until(lambda: b'"id": 2' in out.getvalue() or b'"id":2' in out.getvalue(), 5), out.getvalue()
        finally:
            os.close(w)
            th.join(10)
            M.call_tool = real
            ws._mcp_jobs.wait(15)
        answers = [json.loads(x) for x in out.getvalue().splitlines() if x.strip()]
        assert [a.get("id") for a in answers] == [2] and answers[0]["result"] == {}, answers   # none for id 1
        assert not th.is_alive()


def _post(port, body, session=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if session:
        headers["Mcp-Session-Id"] = session
    c.request("POST", "/mcp", body=json.dumps(body).encode(), headers=headers)
    r = c.getresponse()
    return r.status, r.read()


def test_http_cancel_reaches_only_its_own_session():
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(d)
        ws.mcp_options = M.Options(wait=20)
        real, started = M.call_tool, threading.Event()
        M.call_tool = _slow(real, started)
        srv, _ = H.serve_in_thread(ws, token=None)
        port = srv.server_address[1]
        try:
            got = {}
            th = threading.Thread(target=lambda: got.update(r=_post(port, _call(3, "librarian_run", {"bom": "b.csv"}), "s-a")))
            th.start()
            assert started.wait(10)
            assert _post(port, _cancel(3), "s-b")[0] == 202  # another session's id 3: not this call
            time.sleep(0.3)
            assert _jobs_of(ws, "librarian_run")[0]["state"] == "running"
            assert _post(port, _cancel(3), "s-a")[0] == 202
            th.join(10)
            assert not th.is_alive() and got["r"] == (202, b""), got
            assert _until(lambda: _jobs_of(ws, "librarian_run")[0]["state"] == "cancelled")
        finally:
            srv.shutdown()
            srv.server_close()
            M.call_tool = real
            ws._mcp_jobs.wait(15)
