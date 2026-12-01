"""Oliver's decision 2026-12-01 (thread "Fix security issues from code review"): over MCP, writing out HELD parts
(include_held on export_parts, kicad_dblib, tool_packages) needs the person's OK on the local page, the same way a
release anyway does. One OK covers one call with the same held parts. Merging duplicates, upkeep and the A365 push
are left as they are, by his choice."""
from ecadlib import confirm as CF
from tests.fixtures_lite import lite
from tests.test_security1123_approvals import ANN, _answer, _call, _demo


def _ask(ws, tool, bom, **extra):
    return _call(ws, tool, bom=bom, include_held=True, **extra)


@lite
def test_held_parts_are_not_exported_over_mcp_without_the_persons_ok(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    err, text = _ask(ws, "export_parts", bom)
    assert err and "held" in str(text) and "ecadlib page" in str(text), text
    reqs = [r for r in CF.pending(ws.root) if r["kind"] == "export_held"]
    assert len(reqs) == 1 and part in reqs[0]["show"]["parts"] and reqs[0]["tool"] == "export_parts", reqs
    assert not list((ws.root).rglob("parts*.csv"))                     # nothing was written
    # what the page shows, and what "yes" does
    from ecadlib.ui import server as S
    shown = next(w for w in S.confirm_list(ws.root)["waiting"] if w["id"] == reqs[0]["id"])
    assert any(part in line for line in shown["lines"]) and "export_parts" in shown["asks"] and not shown["reason"]
    assert _answer(ws.root, reqs[0]["id"], "yes", ANN) == 0
    err, text = _ask(ws, "export_parts", bom)                           # now it runs, once
    assert not err, text
    err, text = _ask(ws, "export_parts", bom)                           # and the OK is used up
    assert err and "held" in str(text), text


@lite
def test_without_include_held_nothing_is_asked(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    err, text = _call(ws, "export_parts", bom=bom)
    assert not err, text
    assert not CF.pending(ws.root)


@lite
def test_the_ok_is_for_that_tool_and_those_parts(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    _ask(ws, "export_parts", bom)
    rid = next(r["id"] for r in CF.pending(ws.root) if r["kind"] == "export_held")
    assert _answer(ws.root, rid, "yes", ANN) == 0
    err, text = _ask(ws, "kicad_dblib", bom)                            # another tool: asked again
    assert err and "held" in str(text), text
    err, text = _ask(ws, "tool_packages", bom)
    assert err and "held" in str(text), text


@lite
def test_no_on_the_page_drops_the_request(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    _ask(ws, "export_parts", bom)
    rid = next(r["id"] for r in CF.pending(ws.root) if r["kind"] == "export_held")
    from ecadlib.ui import server as S
    S.confirm_answer(ws.root, {"id": rid, "answer": "no"})
    assert not CF.pending(ws.root)
    err, text = _ask(ws, "export_parts", bom)
    assert err, text


@lite
def test_include_held_is_asked_even_when_nothing_is_held_now(tmp_path, monkeypatch):
    """The KiCad export writes, marked held, a part that fails its own export check only with include_held."""
    from ecadlib.ui import server as S
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    plan = ws._plan(bom)[1]
    import json
    items = json.loads(plan.read_text())
    for it in items:
        it["status"] = "ready" if it.get("status") == "held" else it.get("status")
    plan.write_text(json.dumps(items))
    err, text = _ask(ws, "tool_packages", bom)
    assert err and "include_held" in str(text), text
    shown = S.confirm_list(ws.root)["waiting"][0]
    assert "0 held now" in shown["asks"] and any("none held now" in x for x in shown["lines"]), shown
