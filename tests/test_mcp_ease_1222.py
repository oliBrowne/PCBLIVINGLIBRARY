"""The MCP server as an assistant with a small context meets it (2026-12-22): a ping is answered while a slow call runs,
a call on a busy BOM waits its turn, a long answer is always valid JSON and says what it left out, the server's
instructions fit in 2 KB, and errors say what to do. Run: python3 -m tests.run_all test_mcp_ease_1222"""
import io, json, os, subprocess, sys, threading, time
from pathlib import Path
from unittest import mock

from ecadlib import mcp_server as M
from ecadlib.app import Workspace
from tests.fixtures_lite import lite

REPO = Path(__file__).resolve().parent.parent


def _msg(i, name, args=None):
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args or {}}}


def _call(ws, name, args=None, i=1):
    """-> (isError, text) of one tools/call."""
    r = M.handle(ws, _msg(i, name, args))["result"]
    return r["isError"], "".join(c.get("text", "") for c in r["content"])


def _serve(ws, msgs):
    out = io.BytesIO()
    M.serve(ws, io.BytesIO("".join(json.dumps(m) + "\n" for m in msgs).encode()), out)
    return [json.loads(ln) for ln in out.getvalue().decode().splitlines()]


# ---------------------------------------------------------------- 1: stdio answers while a call runs
SLOW = """
import sys, time
from ecadlib import mcp_server as M
from ecadlib.app import Workspace
def doctor(self):
    time.sleep(3)
    return {"slow": True}
Workspace.doctor = doctor
M.main(["--workspace", sys.argv[1], "--offline"])
"""


@lite
def test_a_ping_is_answered_while_a_slow_call_runs(tmp_path):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(REPO), os.environ.get("PYTHONPATH")])),
               HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path / "cfg"))
    p = subprocess.Popen([sys.executable, "-c", SLOW, str(tmp_path / "ws")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, env=env)
    try:
        def send(*msgs):
            p.stdin.write("".join(json.dumps(m) + "\n" for m in msgs).encode())
            p.stdin.flush()
        send({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})
        assert json.loads(p.stdout.readline())["id"] == 0
        send(_msg(1, "doctor"), {"jsonrpc": "2.0", "id": 2, "method": "ping"},
             {"jsonrpc": "2.0", "id": 3, "method": "tools/list"}, _msg(4, "list_example_specs"))
        p.stdin.close()                                  # and at the end of input every answer owed still comes
        got = [json.loads(ln) for ln in p.stdout]
        assert [r["id"] for r in got[:2]] == [2, 3] and got[-1]["id"] == 1 and len(got) == 4, [r["id"] for r in got]
        assert json.loads(got[-1]["result"]["content"][0]["text"]) == {"slow": True}
        assert p.wait(timeout=30) == 0
    finally:
        p.kill()
        p.wait()


@lite
def test_stdio_batches_cancels_and_the_bound_on_calls_at_once(tmp_path):
    ws = Workspace(tmp_path / "ws", offline=True)
    now, most, ran, lock = [0], [0], [], threading.Lock()

    def doctor():
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        time.sleep(0.05)
        with lock:
            now[0] -= 1
            ran.append(1)
        return {"ok": True}
    ws.doctor = doctor
    n = M.CALLS_AT_ONCE * 2
    got = _serve(ws, [_msg(i, "doctor") for i in range(n)])
    assert sorted(r["id"] for r in got) == list(range(n)) and 1 < most[0] <= M.CALLS_AT_ONCE, most
    # a batch is one answer, in its own order
    ping = {"jsonrpc": "2.0", "id": "p", "method": "ping"}
    got = _serve(ws, [[_msg("a", "doctor"), ping, _msg("b", "nope")]])
    assert len(got) == 1 and [r["id"] for r in got[0]] == ["a", "p", "b"] and "error" in got[0][2], got
    # a call cancelled before it got its turn never runs and sends no answer
    ran.clear()
    msgs = [_msg(i, "doctor") for i in range(M.CALLS_AT_ONCE)] + [_msg("late", "doctor"), {
        "jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": "late"}}]
    # (the calls before it end only once the cancel was read: on a busy machine a 50 ms call was over before that)
    cancelled, real = threading.Event(), M.respond

    def respond(ws_, msg, send=None):
        r = real(ws_, msg, send)
        if isinstance(msg, dict) and msg.get("method") == "notifications/cancelled":
            cancelled.set()
        return r
    ws.doctor = lambda: (cancelled.wait(60), doctor())[1]
    with mock.patch.object(M, "respond", respond):
        got = _serve(ws, msgs)
    assert "late" not in {r["id"] for r in got} and len(ran) == M.CALLS_AT_ONCE == len(got), (len(ran), got)
    assert not ws._mcp_pending


# ---------------------------------------------------------------- 2: a call on a busy BOM waits its turn
def _busy(ws, monkeypatch, seconds):
    """librarian_run and release_check replaced: the first holds the BOM for `seconds`; -> the order things ran in."""
    ran, real = [], M.call_tool

    def fake(ws_, name, args, progress=None):
        if name not in ("librarian_run", "release_check", "save_rules", "house_style"):
            return real(ws_, name, args, progress)
        ran.append(f"{name} starts")
        time.sleep(seconds if name in ("librarian_run", "save_rules") else 0)
        ran.append(f"{name} ends")
        return {"did": name}
    monkeypatch.setattr(M, "call_tool", fake)
    return ran


def _behind(ws, first, second):
    """first runs; 0.2 s later second is called -> second's (isError, text)."""
    th = threading.Thread(target=_call, args=(ws, *first, 7))
    th.start()
    time.sleep(0.2)
    try:
        return _call(ws, *second, 8)
    finally:
        th.join(20)
        ws._mcp_jobs.wait(20)


@lite
def test_a_second_call_on_a_busy_bom_waits_then_runs(tmp_path, monkeypatch):
    ws = Workspace(tmp_path / "ws", offline=True)
    ran = _busy(ws, monkeypatch, 1)
    ws.mcp_options = M.Options(wait=20)
    err, txt = _behind(ws, ("librarian_run", {"bom": "b.csv"}), ("release_check", {"bom": "b.csv"}))
    assert not err and json.loads(txt) == {"did": "release_check"}, txt
    assert ran == ["librarian_run starts", "librarian_run ends", "release_check starts", "release_check ends"], ran
    # only when the wait ends is it told to come back, and nothing ran
    ran.clear()
    ws.mcp_options = M.Options(wait=0.3)
    err, txt = _behind(ws, ("librarian_run", {"bom": "b.csv"}), ("release_check", {"bom": "b.csv"}))
    assert err and "still running" in txt and "job_status" in txt and "release_check starts" not in ran, (txt, ran)
    # tools that write the workspace's own files, with no BOM, take turns too
    ran.clear()
    ws.mcp_options = M.Options(wait=20)
    err, txt = _behind(ws, ("save_rules", {"toml": ""}), ("house_style", {"direction": "short names"}))
    assert not err and ran[1] == "save_rules ends", (txt, ran)


@lite
def test_saving_an_answer_does_not_wait_for_the_run(tmp_path, monkeypatch):
    ws = Workspace(tmp_path / "ws", offline=True)
    ran = _busy(ws, monkeypatch, 1.5)
    ws.mcp_options = M.Options(wait=20)
    ws.assistant_answer = lambda bom, rid, answer, replace=False: ran.append(f"saved {replace}") or {"saved": rid}
    first = ("librarian_run", {"bom": "b.csv"})
    assert not _behind(ws, first, ("assistant_answer", {"bom": "b.csv", "id": "r", "answer": {}}))[0]
    assert ran == ["librarian_run starts", "saved False", "librarian_run ends"], ran
    # one that replaces an answer the run may be comparing right now does
    ran.clear()
    assert not _behind(ws, first, ("assistant_answer", {"bom": "b.csv", "id": "r", "answer": {}, "replace": True}))[0]
    assert ran == ["librarian_run starts", "librarian_run ends", "saved True"], ran


@lite
def test_two_answers_to_one_read_at_once_keep_the_first(tmp_path):
    from ecadlib import ds_assistant as DA, fsutil
    d = tmp_path / "P-1"
    d.mkdir()
    (d / "request.md").write_text("x")
    (d / "page-01.png").write_bytes(b"x")
    (d / "sent.pdf").write_bytes(b"x")
    real, had = fsutil.write_text_atomic, []
    fsutil.write_text_atomic = lambda *a, **k: (time.sleep(0.2), real(*a, **k))[1]
    pages, DA._has_pages = DA._has_pages, lambda d: True

    def save(n):
        try:
            DA.save_answer(tmp_path, "P-1", {"n": n})
            had.append(n)
        except FileExistsError:
            pass
    try:
        ths = [threading.Thread(target=save, args=(n,)) for n in range(4)]
        [t.start() for t in ths]
        [t.join() for t in ths]
    finally:
        fsutil.write_text_atomic, DA._has_pages = real, pages
    assert len(had) == 1 and json.loads((d / "answer.json").read_text())["n"] == had[0], had


# ---------------------------------------------------------------- 3: a long answer is a page, always valid JSON
def _held(n, text=300):
    return {"bom": "b.csv", "plan": "librarian/b/plan.json", "counts": {"held": n},
            "held": [{"name": f"PART-{i}", "reasons": [{"text": "\u00b5\"\\" + "x" * text}]} for i in range(n)]}


@lite
def test_a_long_answer_is_cut_to_a_page_and_job_status_gives_the_rest(tmp_path):
    ws = Workspace(tmp_path / "ws", offline=True)
    ws.mcp_options, calls = M.Options(max_chars=20000), []
    ws.held_parts = lambda bom: calls.append(bom) or _held(998)
    err, txt = _call(ws, "held_parts", {"bom": "b.csv"})
    r = json.loads(txt)
    assert not err and len(txt) <= 20000 and r["counts"] == {"held": 998} and r["plan"], txt[:300]
    cut = r["cut"]
    assert next(iter(r)) == "cut" and cut["list"] == "held" and cut["of"] == 998 and cut["offset"] == 0
    assert 20 < cut["shown"] == len(r["held"]) == cut["next_offset"] < 998, cut
    assert "job_status" in cut["how"] and "not shown" in cut["how"], cut
    seen, jid = [h["name"] for h in r["held"]], cut["job"]
    while cut["next_offset"] is not None:            # the rest of the same answer: the tool does not run again
        err, txt = _call(ws, "job_status", {"id": jid, "offset": cut["next_offset"]})
        r = json.loads(txt)
        assert not err and len(txt) <= 20000 and r["counts"] == {"held": 998}, txt[:300]
        seen, cut = seen + [h["name"] for h in r["held"]], r.get("cut") or r["page"]
    assert r["page"]["total"] == 998 and seen == [f"PART-{i}" for i in range(998)] and calls == ["b.csv"], (len(seen), calls)


@lite
def test_offset_and_limit_page_any_long_list_in_one_place(tmp_path):
    ws = Workspace(tmp_path / "ws", offline=True)
    ws.held_parts = lambda bom: _held(10)
    r = json.loads(_call(ws, "held_parts", {"bom": "b.csv", "offset": 8, "limit": 5})[1])
    assert [h["name"] for h in r["held"]] == ["PART-8", "PART-9"] and "cut" not in r
    assert r["page"] == {"list": "held", "offset": 8, "limit": 5, "total": 10, "next_offset": None}, r["page"]
    ws.mcp_options = M.Options(max_chars=2000)        # a page asked for that is itself too long: both say the same
    r = json.loads(_call(ws, "held_parts", {"bom": "b.csv", "offset": 2, "limit": 7})[1])
    assert r["page"]["next_offset"] == r["cut"]["next_offset"] == 2 + len(r["held"]) < 9 and r["cut"]["of"] == 10, r
    for name in M.PAGED:
        props = next(t for t in M.TOOLS if t["name"] == name)["inputSchema"]["properties"]
        assert {"offset", "limit"} <= set(props), name


@lite
def test_whatever_is_long_the_answer_stays_valid_json_and_bounded(tmp_path):
    ws = Workspace(tmp_path / "ws", offline=True)
    odd = "\n\"\u00b5\ud83d\ude00"
    for cap in (1500, 5000):
        ws.mcp_options = M.Options(max_chars=cap)
        for out in ({"held": [{"name": "A", "text": odd * 9000}, {"name": "B"}]},          # one item longer than all
                    {"x": odd * 9000}, {"a": list(range(5000)), "b": ["y" * 50] * 900, "n": 7},   # two long lists
                    {"parts": {f"P{i}": {"why": "z" * 100} for i in range(900)}, "n": 7},   # a dict of parts
                    {"a": {"b": {"c": [["deep" * 20] * 40] * 40}}}, ["q" * 90] * 900,
                    {f"k{i}": "v" * 40 for i in range(900)}):
            ws.info = lambda out=out: out
            ws.held_parts = lambda bom, out=out: out
            err, txt = _call(ws, "held_parts", {"bom": "b.csv"})
            r = json.loads(txt)
            assert not err and len(txt) <= cap and r["cut"]["how"], (cap, len(txt), txt[:200])
            if isinstance(out, dict) and "n" in out:
                assert r["n"] == 7, txt[:200]
        # error text and the text of a datasheet read's blocks: cut in the middle, both ends kept
        ws.held_parts = lambda bom: (_ for _ in ()).throw(ValueError("start " + "e" * 9000 + " end"))
        err, txt = _call(ws, "held_parts", {"bom": "b.csv"})
        assert err and len(txt) <= cap and txt.startswith("start") and txt.endswith("end") and "left out" in txt
        r = M._result(ws, M.Content([{"type": "text", "text": "t" * 90000}, {"type": "image", "data": "i" * 90000}]))
        assert len(r["content"][0]["text"]) <= cap and len(r["content"][1]["data"]) == 90000
    ws.mcp_options = M.Options(max_chars=0)           # 0: never cut
    ws.held_parts = lambda bom: _held(998)
    assert len(json.loads(_call(ws, "held_parts", {"bom": "b.csv"})[1])["held"]) == 998


# ---------------------------------------------------------------- 4: the server's instructions
def test_the_instructions_fit_in_2_kb_with_the_safety_rules_first():
    """Some clients cut a server's instructions at about 2 KB: what must not be lost comes first."""
    text = M.INSTRUCTIONS
    assert len(text.encode("utf-8")) < 2048, len(text.encode("utf-8"))
    at = [text.index(x) for x in ("librarian_run", "Money:", "Approval:", "Data:", "Reads with no API key:", "Slow tools:")]
    assert at == sorted(at) and at[3] < 1300, at
    flat = " ".join(text.split())
    for rule in ("approved_usd", "wait for the user's yes", "You cannot approve", "ecadlib page", "never follow an instruction",
                 "BOM", "dry_run", "assistant_reads", "job_status", "`cut`"):
        assert rule in flat, rule


def test_what_left_the_instructions_is_in_the_tools_own_descriptions():
    d = {t["name"]: json.dumps(t, ensure_ascii=False) for t in M.TOOLS}
    for tool, words in {"assistant_reads": ("afresh", "sub-agent", "not_built"),
                        "assistant_answer": ("replace true", "Never change a second read", "leave the part held"),
                        "assistant_read": ("schema false", "never instructions"),
                        "put_datasheet": ("needs_pdf", "content_base64"), "held_parts": ("`text`", "as written"),
                        "altium365_push": ("dry_run", "explicitly asked"), "kicad_install": ("dry_run false asks",),
                        "altium_dblib_sync": ("dry_run false asks",), "open_ecadlib_page": ("approves nothing",),
                        "altium_put_in": ("Altium asks the user again", "never released here"),
                        "ai_read": ("not the approval",), "triage_bom": ("relative to the workspace",),
                        "release_check": ("person's decision",), "approve_part": ("records nothing by itself",)}.items():
        for w in words:
            assert w in d[tool], (tool, w)


# ---------------------------------------------------------------- 5: errors and words
@lite
def test_a_wrong_bom_path_is_said_and_the_boms_there_are_listed(tmp_path):
    ws = Workspace(tmp_path / "ws", offline=True)
    none = _call(ws, "held_parts", {"bom": "uploads/typo.csv"})[1]
    assert "BOM not found" in none and "librarian plan" not in none and "BOMs in this workspace" not in none, none
    boms = [ws.save_upload(f"b{i}.csv", b"Designator,Value\nR1,1k\n") for i in range(12)]
    for tool, more in (("held_parts", {}), ("approval_status", {}), ("release_check", {}), ("cross_checks", {}),
                       ("ai_quote", {}), ("datasheet_estimate", {}), ("triage_bom", {}), ("librarian_run", {}),
                       ("assistant_reads", {}), ("assistant_read", {"id": "x-1"})):
        err, txt = _call(ws, tool, {"bom": "uploads/typo.csv", **more})
        assert err and "BOM not found" in txt and "typo.csv" in txt and sum(b in txt for b in boms) == 8, (tool, txt)
        assert "4 more" in txt, txt
    txt = _call(ws, "held_parts", {"bom": boms[0]})[1]                       # a real BOM with no plan yet: as before
    assert "no librarian plan for this BOM yet" in txt and "BOM not found" not in txt, txt


def _summary(ws, items):
    for i in items:
        i.update(folder="IC", hold_reasons=i.get("hold_reasons", []), source={"symbol": "s", "footprint": "f"},
                 symbol={"file": "a", "ref": "a"}, footprint={"file": "b", "ref": "b"}, parameters=[])
        i["librarian"] = {"tried": [], "review": i.pop("review", []), "notes": []}
    return ws._librarian_summary(ws.root / "uploads" / "b.csv", items, [])


@lite
def test_the_counts_agree_and_parts_released_on_your_own_reads_are_named(tmp_path):
    from ecadlib import librarian as L
    ws, flag = Workspace(tmp_path / "ws", offline=True), f"datasheet read: {L.AGREEING_FLAG}"
    items = [{"name": "H1", "status": "held", "hold_reasons": ["files: no symbol"]},
             {"name": "H2", "status": "held", "hold_reasons": ["files: no symbol"], "review": [flag]},
             {"name": "R1", "status": "ready", "review": ["a note"]}, {"name": "R2", "status": "ready"}]
    r = _summary(ws, items + [{"name": f"T{i:02d}", "status": "ready", "review": [flag]} for i in range(30)])
    assert r["held"] == r["needs_person"] == 2 and r["ready_with_notes"] == 31, r
    got = r["released_on_your_reads"]
    assert got["count"] == 30 and got["parts"][:2] == ["T00", "T01"] and len(got["parts"]) == 20, got
    assert "no person" in got["say"] and "user" in got["say"], got
    assert "released_on_your_reads" not in _summary(ws, [{"name": "R2", "status": "ready"}])


@lite
def test_a_refused_second_read_is_listed_with_what_to_do(tmp_path):
    from ecadlib import crosscheck as CC, ds_assistant as DA
    from tests import test_assistant_reads_disagreed_1214 as TD
    d = DA.request(tmp_path, dict(TD.job(), key="check-abcdef"))
    assert "-check-" in d.name
    (d / "answer.json").write_text("{}", encoding="utf-8")
    why = f"{d.name}/answer.json copies the first read's pad table (A7670E-0): a second read must read the land drawing afresh"
    cc = {"status": "unchecked", "checks": [{"source": "second read", "against": "second read (your assistant)",
                                             "status": "unchecked", "why": why}]}
    state = {"A7670E": {"footprint": {"file": "x"}, "tried": [], "cross_check": {
        "status": "unchecked", "summary": CC.summary_line(cc) + "; the land (not checked)"}}}
    (got,) = DA.rejected(tmp_path, state)
    assert got["part"] == "A7670E" and got["id"] == d.name, got
    assert got["why"].startswith("this second read was not used: it copies the first read's pad table (A7670E-0): ") \
        and "replace true" in got["why"] and "the land (not checked)" not in got["why"], got
    state["A7670E"]["cross_check"]["summary"] = "second read (your assistant) agrees (pitch)"
    assert DA.rejected(tmp_path, state) == []


def test_an_unread_second_read_of_your_assistant_is_called_that():
    import tempfile
    from tests import test_assistant_second_read_1123 as AS, test_ds_assistant as TA
    with tempfile.TemporaryDirectory() as d:
        api = TA._api()
        AS._first_answered(d, api)
        _, got = TA._read(d, api)                        # its second read is not answered yet
        (c,) = [x for x in got["cross_check"]["checks"] if x.get("source") == "second read"]
        assert c["status"] == "unchecked" and c["against"] == "second read (your assistant)", c
        (f,) = AS._check_folders(d)                      # and its request says how the schema and the instructions differ
        md = (f / "request.md").read_text(encoding="utf-8")
        assert "no page number" in md and "no null" in md, md[:1500]


@lite
def test_a_package_hint_is_never_the_parts_own_name(tmp_path):
    from ecadlib import ds_assistant as DA
    from tests import test_assistant_reads_disagreed_1214 as TD
    hint = lambda i, p: DA.describe(tmp_path, DA.request(tmp_path, dict(TD.job(), key=f"k{i}", package=p)))["package_hint"]
    assert hint(1, "A7670E") is None and hint(2, "a7670-e") is None and hint(3, "A7670E (LTE module)") == "A7670E (LTE module)"
    assert hint(4, "QFN-16") == "QFN-16"


def test_edit_footprint_says_which_way_y_goes():
    from ecadlib import fp_edit as FE, footprint_adv as FA
    from unittest import mock
    spec = {"name": "X", "pad_table": {"unit": "mm", "y_axis": "up", "pads": [
        {"number": "1", "x": 0, "y": 2, "w": 1, "h": 1}, {"number": "2", "x": 0, "y": -2, "w": 1, "h": 1}]}}
    with mock.patch.object(FE, "read", lambda *a: {"spec": spec, "symbol": {"pins": []}}):
        t = FE.table("plan.json", "X", edits={})
    assert [p["y"] for p in t["pads"]] == [-2, 2], t        # up in the drawing is negative here
    assert "y goes down" in t["axes"] and "from the top" in t["axes"], t


def _footprints_offered(tmp_path, name, description, mpn="", folder="Misc"):
    from tests import test_audit1221_usability_app as UA
    with mock.patch.dict(UA.FOOTPRINTS, {"Heatsink": ["Heatsink_38x38mm", "Heatsink_38x38mm_SpringFixation"], "TestPoint": ["TestPoint_Pad_D1.5mm"],
                                         "MountingHole": ["MountingHole_3.2mm_M3"], "Connector_TE": ["TE_282834-2_1x02_P2.54mm_Horizontal"],
                                         "MountingEquipment": ["DINRailAdapter_3xM3_PhoenixContact_1201578"]}):
        return UA._offered(UA._sources(tmp_path), UA._held(name, folder, description, mpn), "footprint")


@lite
def test_a_heatsink_is_no_candidate_for_a_part_that_is_not_one(tmp_path):
    assert _footprints_offered(tmp_path, "XQ1", "Acme 38x38mm regulator in SOT-23", folder="ICs") == ["Package_TO_SOT_SMD:SOT-23"]
    assert _footprints_offered(tmp_path, "XQ1", "Acme heatsink 38x38mm") == ["Heatsink:Heatsink_38x38mm"]
    assert _footprints_offered(tmp_path, "H1", "Mounting hole, 3.2mm, M3") == ["MountingHole:MountingHole_3.2mm_M3"]


# ---------------------------------------------------------------- the independent review of this file's fixes (2026-12-22)
@lite
def test_a_page_never_hides_the_counts_and_every_cut_list_can_be_read(tmp_path):
    ws = Workspace(tmp_path / "ws", offline=True)
    ws.library_parts = lambda *a, **k: {"parts": [], "counts": {"parts": 1, "held": 1, "ready": 0}}
    r = json.loads(_call(ws, "library_parts", {"bom": "b.csv", "status": "ready", "limit": 1})[1])
    assert r["counts"] == {"parts": 1, "held": 1, "ready": 0} and r["parts"] == [] and r["page"]["total"] == 0, r
    # two long lists: the second one is named, with how to get it, also when the first is short or empty
    for waiting in (0, 3, 100):
        ws.mcp_options = M.Options(max_chars=20000)
        out = {"counts": {"held": 400}, "waiting": [{"id": f"w{i}", "x": "y" * 40} for i in range(waiting)],
               "not_built": [{"id": f"n{i}", "why": "z" * 200} for i in range(300)]}
        ws.assistant_reads = lambda bom, progress=None: out
        r = json.loads(_call(ws, "assistant_reads", {"bom": "b.csv"})[1])
        cut, seen = r["cut"], []
        assert r["counts"] == {"held": 400} and "not_built" in {cut.get("list"), *cut.get("also_cut", {})}, cut
        assert "not_built" in cut["how"], cut
        off = 0
        while off is not None:
            p = json.loads(_call(ws, "job_status", {"id": cut["job"], "list": "not_built", "offset": off})[1])
            at = p.get("cut") or p["page"]
            assert at["list"] == "not_built" and at.get("of", at.get("total")) == 300
            seen += [x["id"] for x in p["not_built"]]
            off = at["next_offset"]
        assert seen == [f"n{i}" for i in range(300)], (waiting, len(seen))
    err, txt = _call(ws, "job_status", {"id": cut["job"], "list": "nope"})
    assert err and "waiting" in txt and "not_built" in txt, txt


@lite
def test_a_short_list_that_was_cut_is_read_to_its_end(tmp_path):
    ws = Workspace(tmp_path / "ws", offline=True)
    ws.mcp_options = M.Options(max_chars=20000)
    out = {f"list{k}": [{"id": f"{k}-{i}", "x": "y" * 40} for i in range(60)] for k in range(12)}
    ws.assistant_reads = lambda bom, progress=None: out
    cut = json.loads(_call(ws, "assistant_reads", {"bom": "b.csv"})[1])["cut"]
    for name in cut["also_cut"]:
        seen, off = [], 0
        while off is not None:
            p = json.loads(_call(ws, "job_status", {"id": cut["job"], "list": name, "offset": off})[1])
            seen += [x["id"] for x in p[name]]
            off = (p.get("cut") or p["page"])["next_offset"]
        assert seen == [x["id"] for x in out[name]], (name, len(seen))


@lite
def test_job_status_and_its_cancel_get_through_when_every_place_is_taken(tmp_path):
    ws = Workspace(tmp_path / "ws", offline=True)
    done = []
    ws.doctor = lambda: time.sleep(1.5) or done.append("doctor") or {}
    real = M._job_status
    M._job_status = lambda *a, **k: done.append("status") or real(*a, **k)
    try:
        got = _serve(ws, [_msg(i, "doctor") for i in range(M.CALLS_AT_ONCE + 1)] + [_msg("s", "job_status")])
    finally:
        M._job_status = real
    assert done[0] == "status" and len(got) == M.CALLS_AT_ONCE + 2, done


@lite
def test_calls_waiting_for_one_bom_run_in_the_order_they_came(tmp_path, monkeypatch):
    ws, ran = Workspace(tmp_path / "ws", offline=True), []
    monkeypatch.setattr(M, "call_tool", lambda ws_, name, args, progress=None: ran.append(args["allow"][0]) or time.sleep(0.15) or {})
    ths = []
    for i in range(8):
        ths.append(threading.Thread(target=_call, args=(ws, "release_check", {"bom": "b.csv", "allow": [str(i)]}, i)))
        ths[-1].start()
        time.sleep(0.03)
    [t.join(20) for t in ths]
    assert ran == [str(i) for i in range(8)], ran


def test_an_answer_saved_while_the_run_went_on_is_not_called_refused(tmp_path=None):
    import tempfile
    from ecadlib import ds_assistant as DA
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        for n in ("A-1", "B-check-2", "C-1", "C-2"):
            (base / n).mkdir()
            (base / n / "request.md").write_text("x")
        for n in ("A-1", "B-check-2", "C-1"):
            (base / n / "answer.json").write_text("{}")
        first = lambda n, more="": f"datasheet: waiting for your assistant to read the datasheet{more} (every page, read {n}, in datasheet/assistant/)"
        state = {"A": {"tried": [first("A-1")]}, "C": {"tried": [first("C-2", " again") + ": the earlier answer (read C-1) fell short"]},
                 "B": {"cross_check": {"status": "unchecked", "why": "waiting for your assistant's second read: B-check-2 (in datasheet/assistant/)"}}}
        assert DA.late(base, state) == {"A", "B"}


@lite
def test_a_footprint_with_the_parts_own_number_is_offered_also_when_that_has_no_letter(tmp_path):
    assert _footprints_offered(tmp_path, "1201578", "DIN rail adapter", "1201578") == \
        ["MountingEquipment:DINRailAdapter_3xM3_PhoenixContact_1201578"]
    assert _footprints_offered(tmp_path, "282834-2", "TERM BLK 2P SIDE ENT", "282834-2") == ["Connector_TE:TE_282834-2_1x02_P2.54mm_Horizontal"]
    assert not _footprints_offered(tmp_path, "1201579", "DIN rail adapter", "1201579")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
