"""One-click MCP installs: the Claude Desktop extension (mcpb/manifest.json, scripts/build_mcpb.py) and the setup
page's Add to Claude Desktop / Claude Code / Codex (ecadlib.assistant_setup). Every settings file lives in a temp
home folder; nothing is written without the person's Write it (confirm and the preview's digest), and only a page
session may press it. Run:  python3 -m tests.test_mcp_easy_install"""
import http.client, importlib.util, json, os, re, sys, sysconfig, threading, zipfile
from pathlib import Path

from ecadlib import __version__, assistant_setup as AS, easy_setup as ES, mcp_server as MS
from tests.fixtures_lite import lite

ROOT = Path(__file__).resolve().parent.parent
SPEC_KEYS = {"$schema", "manifest_version", "dxt_version", "name", "display_name", "version", "description",
             "long_description", "author", "repository", "homepage", "documentation", "support", "icon", "icons",
             "screenshots", "localization", "server", "tools", "tools_generated", "prompts", "prompts_generated",
             "keywords", "license", "privacy_policies", "compatibility", "user_config", "_meta"}   # MCPB 0.3


def _build_script():
    spec = importlib.util.spec_from_file_location("build_mcpb", ROOT / "scripts" / "build_mcpb.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------------ the .mcpb manifest
def test_mcpb_manifest_is_valid():
    m = json.loads((ROOT / "mcpb" / "manifest.json").read_text(encoding="utf-8"))
    for k in ("manifest_version", "name", "version", "description", "author", "server"):
        assert m.get(k), k
    assert m["manifest_version"] == "0.3" and set(m) <= SPEC_KEYS, set(m) - SPEC_KEYS
    assert re.fullmatch(r"\d+\.\d+\.\d+([-+].+)?", m["version"]) and m["author"]["name"]
    s = m["server"]
    assert s["type"] in ("python", "node", "binary") and (ROOT / "mcpb" / s["entry_point"]).is_file()
    assert s["mcp_config"]["command"] and "${__dirname}/" + s["entry_point"] in s["mcp_config"]["args"]
    assert set(s) <= {"type", "entry_point", "mcp_config"}
    assert set(s["mcp_config"]) <= {"command", "args", "env", "platform_overrides"}
    ws = m["user_config"]["workspace"]
    assert ws["type"] == "directory" and ws["required"] and ws["title"] and ws["description"]
    assert "${user_config.workspace}" in s["mcp_config"]["args"]
    for opt in m["user_config"].values():
        assert set(opt) <= {"type", "title", "description", "required", "default", "multiple", "sensitive", "min", "max"}
    assert "tools" not in m, "the tool list is stamped into the bundle at build time (scripts/build_mcpb.py)"
    assert set(m["compatibility"]["platforms"]) <= {"darwin", "win32", "linux"}


def test_build_script_reads_the_server_tools_without_importing_it():
    assert [t["name"] for t in _build_script().tools()] == [t["name"] for t in MS.TOOLS]


@lite
def test_bundle_holds_the_package_entry_point_and_a_stamped_manifest(tmp_path):
    out = _build_script().build(tmp_path)
    assert out.name == f"ecadlib-{__version__}.mcpb"
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        m = json.loads(z.read("manifest.json"))
        assert {"manifest.json", "icon.png", "server/main.py", "server/lib/ecadlib/mcp_server.py",
                "server/lib/ecadlib/ds_assistant.py", "LICENSE"} <= names
        assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)
        assert m["version"] == __version__ and [t["name"] for t in m["tools"]] == [t["name"] for t in MS.TOOLS]
        assert all(set(t) <= {"name", "description"} and isinstance(t.get("description"), str) for t in m["tools"])
        assert (ROOT / "mcpb" / m["icon"]).is_file()


# ------------------------------------------------------------------ the setup page's Add to <assistant>
def _home(tmp_path, monkeypatch):
    """Every place an assistant keeps its settings, inside tmp_path/home."""
    monkeypatch.setattr(AS, "_program", lambda: None)                      # (whether this Python has the command or not)
    home = tmp_path / "home"
    home.mkdir()
    for k, v in (("HOME", home), ("USERPROFILE", home), ("APPDATA", home / "AppData" / "Roaming"),
                 ("LOCALAPPDATA", home / "AppData" / "Local"), ("XDG_CONFIG_HOME", home / ".config")):
        monkeypatch.setenv(k, str(v))
    for k in ("CODEX_HOME", "CLAUDE_CONFIG_DIR"):
        monkeypatch.setenv(k, "")
    ws = tmp_path / "ws"
    ws.mkdir()
    return home, ws


def _refused(fn, *a):
    try:
        fn(*a)
    except ValueError as e:
        return str(e)
    raise AssertionError("not refused")


@lite
def test_claude_desktop_merge_keeps_other_servers_and_writes_only_on_confirm(tmp_path, monkeypatch):
    home, ws = _home(tmp_path, monkeypatch)
    f = AS.desktop_config()
    assert str(f).startswith(str(home)) and f.name == "claude_desktop_config.json"
    p = ES.assistant_preview(ws, {"client": "claude_desktop"})
    assert not p["can_write"] and "not found" in p["why"]                  # no Claude Desktop: nothing is made
    assert "not found" in _refused(ES.assistant_apply, ws, {"client": "claude_desktop", "digest": p["digest"],
                                                            "confirm": True})
    assert not f.parent.exists()
    f.parent.mkdir(parents=True)
    before = json.dumps({"globalShortcut": "Ctrl+Space", "mcpServers": {
        "files": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "/x"]},
        "ecadlib": {"command": "old-ecadlib", "args": ["mcp"], "env": {"ECADLIB_MCP_WAIT": "30"}}}}, indent=4)
    f.write_text(before, encoding="utf-8")
    p = ES.assistant_preview(ws, {"client": "claude_desktop"})
    assert p["changed"] and p["can_write"] and "1 other server" in p["keeps"] and json.dumps(sys.executable)[1:-1] in p["snippet"] and json.dumps(str(ws.resolve()))[1:-1] in p["snippet"]   # JSON: Windows backslashes are doubled
    assert f.read_text(encoding="utf-8") == before                         # a preview writes nothing
    assert "Write it" in _refused(ES.assistant_apply, ws, {"client": "claude_desktop", "digest": p["digest"]})
    assert "preview" in _refused(ES.assistant_apply, ws, {"client": "claude_desktop", "digest": "0" * 32,
                                                          "confirm": True})
    assert f.read_text(encoding="utf-8") == before and not list(f.parent.glob("*.ecadlib-bak*"))
    w = ES.assistant_apply(ws, {"client": "claude_desktop", "digest": p["digest"], "confirm": True})
    got = json.loads(f.read_text(encoding="utf-8"))
    assert w["written"] and got["globalShortcut"] == "Ctrl+Space" and got["mcpServers"]["files"]["command"] == "npx"
    e = got["mcpServers"]["ecadlib"]
    assert [e["command"], *e["args"]][:len(ES.UC.self_command()) + 1] == ES.UC.self_command() + ["mcp"]
    assert e["args"][e["args"].index("--workspace") + 1] == str(ws.resolve()) and e["env"] == {"ECADLIB_MCP_WAIT": "30"}
    assert Path(w["backup"]).read_text(encoding="utf-8") == before and "    \"" in f.read_text(encoding="utf-8")
    again = ES.assistant_preview(ws, {"client": "claude_desktop"})
    assert not again["changed"] and "already" in again["message"]          # idempotent
    f.write_text("{not json", encoding="utf-8")
    assert "not valid JSON" in _refused(ES.assistant_preview, ws, {"client": "claude_desktop"})


@lite
def test_codex_merge_keeps_tables_and_comments_and_is_idempotent(tmp_path, monkeypatch):
    from ecadlib.rules import toml_module
    T = toml_module()
    home, ws = _home(tmp_path, monkeypatch)
    monkeypatch.setattr(AS, "find", lambda name: None)
    f = AS.codex_config()
    p = ES.assistant_preview(ws, {"client": "codex"})
    assert not p["can_write"] and "Codex was not found" in p["why"]
    f.parent.mkdir(parents=True)
    before = ('# my Codex settings\nmodel = "gpt-5"  # the default\n\n[mcp_servers.files]\ncommand = "npx"\n'
              'args = [\n  "-y",  # quiet\n  "[not a header]",\n]\n\n[mcp_servers.ecadlib]  # mine\n'
              'command = "old"  # the old one\nargs = [\n  "mcp",\n]\ntool_timeout_sec = 300\n\n'
              '[mcp_servers.ecadlib.env]\nECADLIB_MCP_WAIT = "30"\n\n# profiles below\n[profiles.fast]\n'
              'model = "gpt-5-mini"\n')
    f.write_text(before, encoding="utf-8")
    p = ES.assistant_preview(ws, {"client": "codex"})
    assert p["changed"] and p["can_write"] and f.read_text(encoding="utf-8") == before
    assert "[mcp_servers.ecadlib]" in p["snippet"] and "tool_timeout_sec = 300" in p["snippet"]
    assert "Write it" in _refused(ES.assistant_apply, ws, {"client": "codex", "digest": p["digest"], "confirm": "yes"})
    assert f.read_text(encoding="utf-8") == before
    w = ES.assistant_apply(ws, {"client": "codex", "digest": p["digest"], "confirm": True})
    text = f.read_text(encoding="utf-8")
    for keep in ("# my Codex settings", "# the default", "# quiet", "# mine", "# the old one", "# profiles below",
                 '"[not a header]"', "[mcp_servers.ecadlib.env]"):
        assert keep in text, keep
    old, new = T.loads(before), T.loads(text)
    assert new["model"] == "gpt-5" and new["profiles"] == old["profiles"]
    assert new["mcp_servers"]["files"] == old["mcp_servers"]["files"]
    e = new["mcp_servers"]["ecadlib"]
    assert e["command"] == sys.executable and e["args"][e["args"].index("--workspace") + 1] == str(ws.resolve())
    assert e["tool_timeout_sec"] == 300 and e["startup_timeout_sec"] == 30 and e["env"] == {"ECADLIB_MCP_WAIT": "30"}
    assert Path(w["backup"]).read_text(encoding="utf-8") == before
    again = ES.assistant_preview(ws, {"client": "codex"})
    assert not again["changed"]                                            # idempotent: nothing more to write
    w2 = ES.assistant_apply(ws, {"client": "codex", "digest": again["digest"], "confirm": True})
    assert not w2["written"] and f.read_text(encoding="utf-8") == text
    f.unlink()                                                             # a new file: one table, no backup
    p = ES.assistant_preview(ws, {"client": "codex"})
    w = ES.assistant_apply(ws, {"client": "codex", "digest": p["digest"], "confirm": True})
    assert w["written"] and w["backup"] is None and T.loads(f.read_text(encoding="utf-8"))["mcp_servers"]["ecadlib"]
    f.write_text('mcp_servers = { ecadlib = { command = "x" } }\n', encoding="utf-8")   # inline: by hand only
    assert "by hand" in _refused(ES.assistant_preview, ws, {"client": "codex"})


@lite
def test_claude_code_runs_its_cli_only_when_found_and_confirmed(tmp_path, monkeypatch):
    home, ws = _home(tmp_path, monkeypatch)
    ran = []

    class Done:
        returncode, stdout, stderr = 0, "Added stdio MCP server ecadlib", ""
    monkeypatch.setattr(AS.subprocess, "run", lambda args, **kw: ran.append(args) or Done())
    monkeypatch.setattr(AS, "find", lambda name: None)
    p = ES.assistant_preview(ws, {"client": "claude_code"})
    assert not p["can_write"] and "not on this computer's PATH" in p["why"]
    assert p["snippet"].startswith("claude mcp add --scope user ecadlib -- ") and str(ws.resolve()) in p["snippet"]
    assert "PATH" in _refused(ES.assistant_apply, ws, {"client": "claude_code", "digest": p["digest"], "confirm": True})
    cli = str(home / "bin" / "claude")
    monkeypatch.setattr(AS, "find", lambda name: cli if name == "claude" else None)
    p = ES.assistant_preview(ws, {"client": "claude_code"})
    assert p["can_write"] and p["runs"] == [p["snippet"]] and not ran     # the preview runs nothing
    assert "Write it" in _refused(ES.assistant_apply, ws, {"client": "claude_code", "digest": p["digest"]})
    assert not ran
    w = ES.assistant_apply(ws, {"client": "claude_code", "digest": p["digest"], "confirm": True})
    assert w["written"] and len(ran) == 1 and ran[0][:7] == [cli, "mcp", "add", "--scope", "user", "ecadlib", "--"]
    assert ran[0][7:] == p["command"]
    conf = home / ".claude.json"                                           # an older entry: removed, then added
    conf.write_text(json.dumps({"mcpServers": {"ecadlib": {"type": "stdio", "command": "ecadlib", "args": ["mcp"]},
                                               "other": {"command": "x"}}}), encoding="utf-8")
    ran.clear()
    p = ES.assistant_preview(ws, {"client": "claude_code"})
    w = ES.assistant_apply(ws, {"client": "claude_code", "digest": p["digest"], "confirm": True})
    assert [r[1:3] for r in ran] == [["mcp", "remove"], ["mcp", "add"]] and Path(w["backup"]).is_file()
    conf.write_text(json.dumps({"mcpServers": {"ecadlib": {"type": "stdio", "command": p["command"][0],
                                                           "args": p["command"][1:]}}}), encoding="utf-8")
    ran.clear()
    p = ES.assistant_preview(ws, {"client": "claude_code"})
    assert not p["changed"] and not ES.assistant_apply(ws, {"client": "claude_code", "digest": p["digest"],
                                                            "confirm": True})["written"] and not ran


@lite
def test_only_a_page_session_writes_an_assistant_config(tmp_path, monkeypatch):
    from ecadlib.app import Workspace
    from ecadlib.ui import access as AC, server as S
    home, ws = _home(tmp_path, monkeypatch)
    f = AS.desktop_config()
    f.parent.mkdir(parents=True)
    f.write_text('{"mcpServers": {}}', encoding="utf-8")
    srv = S.make_server(Workspace(ws), "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]

    def call(method, path, body=None, key=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        c.request(method, path, body=None if body is None else json.dumps(body),
                  headers={"Content-Type": "application/json", **({AC.HEADER: key} if key else {})})
        x = c.getresponse()
        raw = x.read()
        c.close()
        try:
            return x.status, json.loads(raw)
        except ValueError:
            return x.status, raw
    try:
        st, p = call("POST", "/api/setup/assistant", {"client": "claude_desktop"}, srv.access.key)
        assert st == 200 and p["changed"], p
        yes = {"client": "claude_desktop", "digest": p["digest"], "confirm": True}
        assert call("POST", "/api/setup/assistant/apply", yes)[0] == 401                 # no key
        assert call("POST", "/api/setup/assistant/apply", yes, srv.access.key)[0] == 403  # a program's key
        assert f.read_text(encoding="utf-8") == '{"mcpServers": {}}'
        st, page = call("GET", "/?key=" + srv.access.ticket())                           # the link ecadlib opened
        session = re.search(rb'setItem\("ecadlib_key", "([^"]+)"', page).group(1).decode()
        st, w = call("POST", "/api/setup/assistant/apply", dict(yes, confirm=False), session)
        assert st == 400 and "Write it" in w["error"] and f.read_text(encoding="utf-8") == '{"mcpServers": {}}'
        st, w = call("POST", "/api/setup/assistant/apply", yes, session)
        assert st == 200 and w["written"] and "ecadlib" in json.loads(f.read_text(encoding="utf-8"))["mcpServers"]
    finally:
        srv.shutdown()
        srv.server_close()


# ---------------------------------------------------------------- install test 2026-12-22 (official clients)
@lite
def test_the_written_entry_does_not_run_a_file_of_the_project_it_starts_in(tmp_path, monkeypatch):
    prog = tmp_path / "bin" / ("ecadlib.exe" if os.name == "nt" else "ecadlib")
    prog.parent.mkdir()
    prog.write_text("")
    monkeypatch.setattr(sys, "executable", str(prog.with_name("python")))
    assert AS.server_command(tmp_path)[:2] == [str(prog), "mcp"]
    prog.unlink()                                                      # a checkout with no `ecadlib` command installed
    monkeypatch.setattr(sysconfig, "get_path", lambda *a, **k: str(tmp_path))
    assert AS.server_command(tmp_path)[1:].index("-m") == (sys.version_info >= (3, 11)), "python -P -m ecadlib, where -P is known"


@lite
def test_a_linked_config_stays_a_link_and_a_read_only_one_is_left(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch)
    dots, link = tmp_path / "dots", AS.codex_config()
    link.parent.mkdir(parents=True, exist_ok=True)
    dots.mkdir()
    (dots / "config.toml").write_text('model = "x"\n')
    try:
        link.symlink_to(dots / "config.toml")
    except OSError:                            # Windows lets only some accounts make a link: the file itself then
        monkeypatch.setattr(AS, "codex_config", lambda: dots / "config.toml")
        link = None
    AS.apply("codex", tmp_path / "ws", AS.preview("codex", tmp_path / "ws")["digest"])
    assert (link is None or link.is_symlink()) and "ecadlib" in (dots / "config.toml").read_text()
    (dots / "config.toml").write_text('model = "x"\n')
    (dots / "config.toml").chmod(0o444)
    try:
        AS.apply("codex", tmp_path / "ws", AS.preview("codex", tmp_path / "ws")["digest"])
        raise AssertionError("written")
    except ValueError as e:
        assert "read-only" in str(e)
    finally:
        (dots / "config.toml").chmod(0o644)    # (so that Windows can delete the folder)


def test_the_bundle_leaves_out_a_folder_claude_desktop_did_not_fill_in():
    import importlib.util
    spec = importlib.util.spec_from_file_location("mcpb_main", ROOT / "mcpb" / "server" / "main.py")
    m = importlib.util.module_from_spec(spec)
    path = list(sys.path)
    try:
        spec.loader.exec_module(m)
    finally:
        sys.path[:] = path
    for empty in ("${DOCUMENTS}/ecadlib", "", "${user_config.workspace}"):
        assert m.arguments(["--workspace", empty, "--lib", "/x"]) == ["--lib", "/x"]
    assert m.arguments(["--workspace", "/a b"]) == ["--workspace", "/a b"]


@lite
def test_a_run_can_be_stopped_while_the_bom_is_looked_up(tmp_path):
    from ecadlib.app import Workspace
    ws = Workspace(tmp_path / "ws", offline=True)
    bom = ws.save_upload("b.csv", b"Designator,MPN\n" + b"".join(b"U%d,ABC%d\n" % (i, i) for i in range(1, 9)))
    seen = []

    class Stop(Exception):
        pass

    def progress(done, total, label):
        seen.append((done, total, label))
        if "ABC4" in label:
            raise Stop
    try:
        ws.librarian_run(bom, ai=False, progress=progress)
        raise AssertionError("not stopped")
    except Stop:
        pass
    assert (3, 8, "looking up ABC4") == seen[-1]


if __name__ == "__main__":
    for _n, _f in list(globals().items()):
        if _n.startswith("test_") and callable(_f):
            _f()
            print("ok", _n)
