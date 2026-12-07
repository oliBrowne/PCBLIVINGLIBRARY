"""MCP prompts (slash commands in Claude): the server says it has them, lists bom_to_library,
read_waiting_datasheets and why_held, fills the BOM into the text, names only real tools, keeps the person's
decisions theirs, and refuses an unknown prompt or a missing argument with a clean -32602. Run:
    python3 -m tests.run_all test_mcp_prompts"""
import re, tempfile

from ecadlib import mcp_server as M
from ecadlib.app import Workspace


def _rpc(ws, method, params=None, i=1):
    msg = {"jsonrpc": "2.0", "id": i, "method": method}
    if params is not None:
        msg["params"] = params
    return M.handle(ws, msg)


def test_initialize_offers_prompts_and_list_has_the_three():
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(d)
        caps = _rpc(ws, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                       "clientInfo": {"name": "t", "version": "0"}})["result"]["capabilities"]
        assert caps["prompts"] == {"listChanged": False} and "tools" in caps, caps
        prompts = _rpc(ws, "prompts/list")["result"]["prompts"]
        assert [p["name"] for p in prompts] == ["bom_to_library", "read_waiting_datasheets", "why_held"], prompts
        for p in prompts:
            assert p["description"] and p["title"] and set(p) == {"name", "title", "description", "arguments"}, p
            assert [a["name"] for a in p["arguments"] if a["required"]] == ["bom"], p
        # a server offering only read-only tools has no librarian run to walk through: those prompts are not listed
        ws.mcp_options = M.Options(tools=M.tool_names("read-only"))
        assert _rpc(ws, "prompts/list")["result"]["prompts"] == []
        r = _rpc(ws, "prompts/get", {"name": "bom_to_library", "arguments": {"bom": "b.csv"}})
        assert r["error"]["code"] == -32602 and "unknown prompt" in r["error"]["message"], r


def test_prompts_get_fills_the_bom_and_names_real_tools():
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(d)
        tools = {t["name"] for t in M.TOOLS}
        for name in ("bom_to_library", "read_waiting_datasheets", "why_held"):
            r = _rpc(ws, "prompts/get", {"name": name, "arguments": {"bom": "C:/boards/rev 2/bom.csv"}})["result"]
            msg = r["messages"]
            assert len(msg) == 1 and msg[0]["role"] == "user" and msg[0]["content"]["type"] == "text", r
            text = msg[0]["content"]["text"]
            assert '"C:/boards/rev 2/bom.csv"' in text, text
            # the person's decisions stay theirs
            assert "Never approve, reject, sign off or release a part on the person's behalf" in text
            assert "stop, tell them what it asks" in text
            # every snake_case word that looks like a tool name is one
            named = {w for w in re.findall(r"\b[a-z]+(?:_[a-z0-9]+)+\b", text) if w not in {"summary_only",
                     "content_base64", "not_built", "needs_pdf", "schema_id", "bom_to_library", "refresh_all", "no_datasheet"}}
            assert named <= tools, named - tools
        text = _rpc(ws, "prompts/get", {"name": "bom_to_library", "arguments": {"bom": "b.csv"}})["result"][
            "messages"][0]["content"]["text"]
        order = [text.index(t) for t in ("upload_bom", "triage_bom", "librarian_run", "assistant_reads",
                                         "assistant_read ", "assistant_answer", "release_check")]
        assert order == sorted(order), order
        assert "sign-off on ecadlib's page" in text and "ecadlib start" in text
        one = _rpc(ws, "prompts/get", {"name": "why_held", "arguments": {"bom": "b.csv", "part": "U3"}})["result"]
        assert 'the part "U3"' in one["messages"][0]["content"]["text"]


def test_bom_to_library_numbers_its_steps_once_and_names_newer_tools_only_when_offered():
    """The read loop inside step 4 was numbered 1-5, so "5." came twice; it never mentioned put_datasheet and sent the
    person to `ecadlib start` with open_ecadlib_page there (MCP test 2026-12-07). Those two tools come from other
    PRs: each is named only when the server offers it, so the text is right with or without them."""
    from ecadlib import mcp_prompts as P
    base = {t["name"] for t in M.TOOLS} - {"put_datasheet", "open_ecadlib_page"}
    for extra in (set(), {"put_datasheet"}, {"open_ecadlib_page"}, {"put_datasheet", "open_ecadlib_page"}):
        text = P.get("bom_to_library", {"bom": "b.csv"}, sorted(base | extra))["messages"][0]["content"]["text"]
        top = re.findall(r"(?m)^(\d+)\. ", text)
        assert top == ["1", "2", "3", "4", "5", "6"], top
        assert re.findall(r"(?m)^   ([a-e])\. ", text) == list("abcde"), text
        assert ("put_datasheet" in text) == ("put_datasheet" in extra), (extra, text)
        assert ("no_datasheet" in text) == ("put_datasheet" in extra), (extra, text)
        assert ("open_ecadlib_page" in text) == ("open_ecadlib_page" in extra), (extra, text)
        assert "ecadlib start" in text and "needs_pdf" in text
        alone = P.get("read_waiting_datasheets", {"bom": "b.csv"}, sorted(base | extra))["messages"][0]["content"]["text"]
        assert re.findall(r"(?m)^(\d+)\. ", alone) == ["1", "2", "3", "4", "5"], alone
        assert ("put_datasheet" in alone) == ("put_datasheet" in extra), alone
    with tempfile.TemporaryDirectory() as d:           # over the wire: the server's own tools decide
        r = _rpc(Workspace(d), "prompts/get", {"name": "bom_to_library", "arguments": {"bom": "b.csv"}})["result"]
        text = r["messages"][0]["content"]["text"]
        names = {t["name"] for t in M.TOOLS}
        assert ("put_datasheet" in text) == ("put_datasheet" in names), text
        assert ("open_ecadlib_page" in text) == ("open_ecadlib_page" in names), text


def test_prompts_get_fails_cleanly():
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(d)
        for params, says in (({"name": "nope", "arguments": {"bom": "b.csv"}}, "unknown prompt: nope"),
                             ({"name": "bom_to_library"}, "missing argument(s) for bom_to_library: bom"),
                             ({"name": "why_held", "arguments": {"bom": "  "}}, "missing argument(s) for why_held: bom"),
                             ({"name": "why_held", "arguments": {"bom": "b.csv", "bmo": "x"}}, "invalid argument(s)"),
                             ({"name": "why_held", "arguments": {"bom": 5}}, "invalid argument(s)"),
                             ({"name": "why_held", "arguments": "bom=b.csv"}, "arguments must be an object"),
                             ({}, "unknown prompt: None")):
            r = _rpc(ws, "prompts/get", params, i=7)
            assert r["id"] == 7 and r["error"]["code"] == -32602 and says in r["error"]["message"], (params, r)
