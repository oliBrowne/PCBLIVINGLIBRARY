"""Test audit 2026-12-07: a tester could not reach the page where they answer a request without a terminal, and the
MCP server's workspace (./ecadlib_workspace in the client's start folder) was not the page's (the setup page's).
`ecadlib mcp` now defaults to the setup page's workspace and says where its workspace came from; the tool
open_ecadlib_page starts or reuses ecadlib's own page and opens it in the person's browser, and approves nothing.
Run:  python3 -m tests.test_mcp_page"""
import http.client, json, os, subprocess, sys
from pathlib import Path

from ecadlib import mcp_page as _MP
from tests.fixtures_lite import lite

_FIND_PORT = _MP.find_port                                   # the real one (tests below put a stand-in in its place)
REPO = Path(__file__).resolve().parent.parent


def _settings(workspace):
    home = Path(os.environ["ECADLIB_HOME"])                 # @lite gives each test its own settings folder
    home.mkdir(parents=True, exist_ok=True)
    (home / "settings.json").write_text(json.dumps({"workspace": str(workspace), "setup_done": True}), encoding="utf-8")


def _mcp_info(cwd, *args, env=None):
    """workspace_info from `ecadlib mcp` started in `cwd` (as an assistant app starts it)."""
    call = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": "workspace_info", "arguments": {}}})
    e = {**os.environ, "PYTHONPATH": os.pathsep.join([str(REPO), os.environ["PYTHONPATH"]]), **(env or {})}
    p = subprocess.run([sys.executable, "-m", "ecadlib", "mcp", "--offline", *args], input=call + "\n", text=True,
                       capture_output=True, cwd=cwd, env=e, timeout=120)
    assert p.returncode == 0, p.stderr
    return json.loads(json.loads(p.stdout.splitlines()[-1])["result"]["content"][0]["text"])


@lite
def test_mcp_workspace_defaults_to_the_setup_page(tmp_path, monkeypatch):
    """No --workspace, no $ECADLIB_WORKSPACE: the setup page's folder, also over a ./ecadlib_workspace in the start
    folder, and workspace_info says so."""
    tmp_path = tmp_path.resolve()
    page, start = tmp_path / "page_ws", tmp_path / "start"
    (start / "ecadlib_workspace").mkdir(parents=True)
    _settings(page)
    monkeypatch.setenv("ECADLIB_WORKSPACE", "")
    monkeypatch.setenv("ECADLIB_CONFIG", "")
    info = _mcp_info(start)
    assert info["workspace"] == str(page) and "setup page" in info["workspace_from"], info
    assert "setup_page_workspace" not in info, info
    assert page.is_dir()                                     # made, as the desktop app makes it


@lite
def test_mcp_workspace_falls_back_without_settings_and_flags_win(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    monkeypatch.setenv("ECADLIB_WORKSPACE", "")
    monkeypatch.setenv("ECADLIB_CONFIG", "")
    from ecadlib import firstrun as FR
    where, src = FR.mcp_workspace(tmp_path)                  # no settings.json: the old ./ecadlib_workspace
    assert where == tmp_path / "ecadlib_workspace" and "ecadlib_workspace" in src, (where, src)
    _settings(tmp_path / "page_ws")
    assert FR.mcp_workspace(tmp_path, {"ECADLIB_WORKSPACE": str(tmp_path / "env_ws"),
                                       "ECADLIB_HOME": os.environ["ECADLIB_HOME"]}) == \
        (tmp_path / "env_ws", "$ECADLIB_WORKSPACE")
    info = _mcp_info(tmp_path, "--workspace", str(tmp_path / "flag_ws"))
    assert info["workspace"] == str(tmp_path / "flag_ws") and info["workspace_from"] == "--workspace", info
    assert info["setup_page_workspace"] == str(tmp_path / "page_ws") and "open_ecadlib_page" in info["note"], info


class _App:
    """launcher.App as open_page uses it, without a server."""
    def __init__(self, root, port):
        self.workspace, self.port, self.srv, self.links = str(root), port, object(), 0

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/"

    def link(self, path=""):
        self.links += 1
        return f"{self.url}?key=secret{self.links}{path}"

    def stop(self):
        self.srv = None


def _rig(monkeypatch):
    from ecadlib import mcp_page as MP
    got = {"started": [], "opened": []}

    def start(root, port):
        got["started"].append(port)
        got["app"] = _App(root, port)
        return got["app"]
    monkeypatch.setattr(MP, "_STARTED", {})
    monkeypatch.setattr(MP, "_start", start)
    monkeypatch.setattr(MP, "browser_opener", lambda: (lambda link: got["opened"].append(link) or True))
    monkeypatch.setattr(MP, "find_port", lambda root, port=8765, **k: (port, False))
    return MP, got


@lite
def test_open_page_starts_once_and_reuses_it(tmp_path, monkeypatch):
    MP, got = _rig(monkeypatch)
    a = MP.open_page(tmp_path)
    b = MP.open_page(tmp_path)
    assert got["started"] == [8765] and len(got["opened"]) == 2, got
    assert got["opened"][0] != got["opened"][1]               # a new one-time link each time
    for r in (a, b):
        assert r["opened"] and r["can_answer"] and r["url"] == "http://127.0.0.1:8765/", r
        # the key never reaches the assistant. "key=" and the key's value, not the bare word: the reply names the
        # workspace, and a temp folder can be called tmp0keyrmet (macOS CI on #424, 2026-12-15)
        assert "key=" not in json.dumps(r) and "secret" not in json.dumps(r), r
    assert a["started"] and not b["started"], (a, b)


@lite
def test_open_page_without_a_display_starts_nothing(tmp_path, monkeypatch):
    MP, got = _rig(monkeypatch)
    monkeypatch.setattr(MP, "browser_opener", lambda: None)
    r = MP.open_page(tmp_path)
    assert got["started"] == [] and not r["opened"] and "ecadlib start --workspace" in r["how"], r
    assert MP.has_display({}, "linux") is False and MP.has_display({"DISPLAY": ":0"}, "linux")
    assert MP.has_display({}, "win32") and MP.has_display({}, "darwin")


@lite
def test_open_page_that_cannot_open_a_browser_leaves_nothing_running(tmp_path, monkeypatch):
    MP, got = _rig(monkeypatch)
    monkeypatch.setattr(MP, "browser_opener", lambda: (lambda link: False))
    r = MP.open_page(tmp_path)
    assert got["started"] == [8765] and got["app"].srv is None and not MP._STARTED, r
    assert not r["opened"] and "ecadlib start" in r["how"], r


@lite
def test_open_page_reuses_an_ecadlib_already_running_for_the_workspace(tmp_path, monkeypatch):
    """`ecadlib start` runs for this workspace on 8766 (8765: another workspace's): nothing new starts, its page is
    opened with a link asked of it, and the assistant is told where the person answers."""
    from ecadlib.ui import access as AC
    MP, got = _rig(monkeypatch)
    monkeypatch.setattr(MP, "find_port", _FIND_PORT)
    probe = {8765: ("ecadlib", str(tmp_path / "other")), 8766: ("ecadlib", str(tmp_path))}
    monkeypatch.setattr(AC, "link", lambda port, path="": f"http://127.0.0.1:{port}/?key=prog{path}")
    r = MP.open_page(tmp_path, port=8765, probe=lambda p, h, timeout=1.0: probe.get(p, (None, None)),
                     free=lambda p: True)
    assert got["started"] == [] and got["opened"] == ["http://127.0.0.1:8766/?key=prog"], got
    assert r["opened"] and not r["can_answer"] and "Open ecadlib" in r["how"] and "prog" not in json.dumps(r), r


@lite
def test_find_port_skips_other_workspaces_and_other_programs(tmp_path):
    probe = {8765: ("ecadlib", str(tmp_path / "other")), 8766: ("other", None), 8767: (None, None)}
    f = lambda p, h, timeout=1.0: probe.get(p, (None, None))
    assert _FIND_PORT(tmp_path, 8765, probe=f, free=lambda p: True) == (8767, False)
    probe[8770] = ("ecadlib", str(tmp_path))
    assert _FIND_PORT(tmp_path, 8765, probe=f, free=lambda p: True) == (8770, True)


@lite
def test_open_page_changes_no_approval_and_is_not_destructive(tmp_path, monkeypatch):
    """The tool approves nothing: a waiting request stays waiting, word for word, and no grant is written. It takes
    no answer, and its annotations say it is not destructive and changes nothing outside the workspace."""
    from ecadlib import confirm as CF, mcp_server as M
    from ecadlib.app import Workspace
    MP, got = _rig(monkeypatch)
    ws = Workspace(tmp_path / "ws", offline=True)
    r = CF.request(ws.root, "approve_part", {"plan": "p.json", "part": "R1", "decision": "approve", "role": "",
                                             "comment": ""}, {"bom": "b.csv", "plan": "p.json", "part": "R1"})
    before = sorted((f.name, f.read_bytes()) for f in (ws.root / CF.REQUESTS).glob("*.json"))
    out = M.call_tool(ws, "open_ecadlib_page", {"request_id": r["id"].lower()})
    out2 = M.call_tool(ws, "open_ecadlib_page", {"part": "R1"})
    assert sorted((f.name, f.read_bytes()) for f in (ws.root / CF.REQUESTS).glob("*.json")) == before
    assert [x["id"] for x in CF.pending(ws.root)] == [r["id"]] and not CF.grants_dir().exists()
    assert out["url"].endswith(f"#confirm={r['id']}") and out2["url"] == out["url"], (out, out2)
    assert got["opened"][0].endswith(f"#confirm={r['id']}"), got
    t = next(t for t in M.TOOLS if t["name"] == "open_ecadlib_page")
    assert t["annotations"]["destructiveHint"] is False and t["annotations"]["openWorldHint"] is False, t
    assert set(t["inputSchema"]["properties"]) == {"request_id", "part", "bom"}, t   # nothing to answer with
    miss = M.call_tool(ws, "open_ecadlib_page", {"request_id": "ZZZZZZ"})
    assert "no request ZZZZZZ" in miss["note"] and miss["url"].endswith("#confirm"), miss


@lite
def test_a_request_for_the_person_names_open_ecadlib_page(tmp_path):
    from ecadlib import confirm as CF, mcp_server as M
    from ecadlib.app import Workspace
    ws = Workspace(tmp_path / "ws", offline=True)
    e = CF.NeedsPerson("Not recorded: ...", {"id": "ABC234"})
    assert "open_ecadlib_page with request_id 'ABC234'" in M._page_hint(ws, e)
    assert M._page_hint(ws, ValueError("x")) == ""
    ws.mcp_options = M.Options(tools={"workspace_info"})
    assert M._page_hint(ws, e) == ""                          # not offered: not named


@lite
def test_the_page_this_tool_starts_is_local_and_the_assistant_cannot_answer_on_it(tmp_path, monkeypatch):
    """A real page: started once on 127.0.0.1, reused, and an answer sent with the run's key (what any program of
    this user, an assistant with a shell included, can read) is refused; the request stays waiting."""
    from ecadlib import confirm as CF, mcp_page as MP
    from ecadlib.app import Workspace
    from ecadlib.ui import access as AC
    links = []
    monkeypatch.setattr(MP, "_STARTED", {})
    ws = Workspace(tmp_path / "ws", offline=True)
    r = CF.request(ws.root, "approve_part", {"plan": "p.json", "part": "R1", "decision": "approve", "role": "",
                                             "comment": ""}, {"bom": "b.csv", "plan": "p.json", "part": "R1"})
    try:
        a = MP.open_page(ws.root, r["id"], port=18950, opener=lambda link: links.append(link) or True)
        b = MP.open_page(ws.root, port=18950, opener=lambda link: links.append(link) or True)
        app = MP._STARTED[str(ws.root)]
        assert a["started"] and not b["started"] and app.host == "127.0.0.1" and len(links) == 2, (a, b)
        port = app.port
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("POST", "/api/confirm/answer", body=json.dumps({"id": r["id"], "answer": "yes"}),
                  headers={**AC.header_for(port), "Content-Type": "application/json", "Host": f"127.0.0.1:{port}"})
        resp = c.getresponse()
        resp.read()
        assert resp.status == 403, resp.status
        assert [x["id"] for x in CF.pending(ws.root)] == [r["id"]]
    finally:
        for app in list(MP._STARTED.values()):
            app.stop()
        MP._STARTED.clear()


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok", n)
