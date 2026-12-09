"""docs/mcp.md lists every MCP tool. Before: 21 of the 58 tools (triage_history, preview_footprint, part_candidates,
doctor, ...) were named nowhere in the docs, and the docs said "about 50 tools". After: an "Every tool" table with one
row per tool, the total and the core count taken from the server, so a new tool fails here until it is documented.
`ecadlib mcp --help` said "core (24" while core had 27 tools; it now takes both counts from the server.
Run:
    python3 -m tests.run_all test_mcp_docs_every_tool_1209"""
import os, re

from ecadlib import mcp_server as M

DOC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "mcp.md")


def _doc():
    with open(DOC, encoding="utf-8") as f:
        return f.read()


def _table_rows(doc):
    sec = doc.split("## Every tool", 1)[1].split("\n## ", 1)[0]
    return {m.group(1): m.group(0) for m in re.finditer(r"^\| `([a-z0-9_]+)` \|.*$", sec, re.M)}


def test_every_tool_has_a_row():
    rows = _table_rows(_doc())
    names = [t["name"] for t in M.TOOLS]
    assert sorted(rows) == sorted(names), (sorted(set(names) - set(rows)), sorted(set(rows) - set(names)))


def test_rows_say_what_each_tool_changes_and_whether_it_is_core():
    for name, row in _table_rows(_doc()).items():
        cells = [c.strip() for c in row.strip("|").split("|")]
        if name in M.READ_ONLY:
            assert cells[2] == "changes nothing", row
        elif name in M.DESTRUCTIVE:
            assert cells[2].startswith("may overwrite"), row
        else:
            assert cells[2] == "writes in the workspace", row
        assert (cells[3] == "yes") == (name in M.CORE), row


def test_counts_match_the_server():
    doc = _doc()
    assert f"ecadlib has {len(M.TOOLS)} tools" in doc
    assert f"({len(M.CORE)} tools)" in doc
    assert f"the {len(M.CORE)} tools that" in doc


def test_help_counts_come_from_the_server():
    import inspect
    src = inspect.getsource(M)
    assert "core (24" not in src
    assert "core ({len(CORE)}" in src and "all (default, {len(TOOLS)})" in src
