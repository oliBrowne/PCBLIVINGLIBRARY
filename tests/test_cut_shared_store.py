"""The shared store of checked parts was removed on 2026-12-15. What an older ecadlib left behind must still load, and a
part it built from the store (or released because a store record agreed with it) must be held, never released
silently. Plain functions, no pytest needed:
    python3 -m tests.run_all test_cut_shared_store"""
import json
import tempfile
from pathlib import Path

from ecadlib import legacy_store as LS, messages as M, release_check as RC, rules as RU
from tests.fixtures_lite import lite

KID = "0123456789abcdef0123456789abcdef"
OLD_TOML = ('[sources]\norder = ["store", "kicad", "standard", "datasheet", "easyeda"]\n'
            '[store]\nurl = "https://raw.githubusercontent.com/someone/parts/main"\naccept = "checked"\n'
            'mode = "snapshot"\nsnapshot = ""\n')
OFF_TEXT = ("this part came from the shared store, which is switched off, so withdrawals cannot be checked: release it "
            "yourself or switch the store on")   # what an older ecadlib wrote for a store part with the store off


def test_an_old_rules_file_with_a_store_section_loads_and_says_so_once():
    r = RU.load(RU.parse_text(OLD_TOML))
    assert "store" not in r and "store" not in RU.effective(r)
    assert r["sources"]["order"] == ["kicad", "standard", "datasheet", "easyeda"]
    notes = RU.removed_notes(r)
    assert len(notes) == 2 and all(n.startswith(RU.STORE_GONE) for n in notes), notes
    assert any("[store] section" in n for n in notes) and any('"store" in [sources] order' in n for n in notes)
    assert RU.removed_notes(RU.load({})) == [] and RU.removed_notes(RU.load({"naming": {"case": "upper"}})) == []
    # a value the old checks refused (or one nothing knows) is ignored too: the section is gone, not checked
    assert "store" not in RU.load({"store": {"accept": "bogus", "colour": "red"}})
    # the build's rules hash is the one a file without those settings gives (nothing is built otherwise)
    from ecadlib.rebuild import rules_hash
    plain = RU.load(RU.parse_text('[sources]\norder = ["kicad", "standard", "datasheet", "easyeda"]\n'))
    assert rules_hash(r) == rules_hash(plain) == rules_hash(RU.load({}))


def test_an_order_that_named_only_the_store_builds_with_the_usual_sources(tmp_path=None):
    """[sources] order = ["store"] (or --sources store) was the whole list: without the store it would build nothing and
    hold every part as "no symbol model / no footprint model". It gets the usual sources instead, and says so."""
    r = RU.load(RU.parse_text('[sources]\norder = ["store"]\n'))
    assert r["sources"]["order"] == list(RU.DEFAULT_SOURCES)
    notes = RU.removed_notes(r)
    assert len(notes) == 2 and "only source" in notes[1] and "kicad" in notes[1], notes


@lite
def test_a_librarian_run_asked_for_the_store_alone_uses_the_usual_sources(tmp_path):
    from ecadlib import librarian as L
    bom = tmp_path / "bom.csv"
    bom.write_text("Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description\n"
                   "R1,1,10k,0603,Yageo,RC0603FR-0710KL,RES 10k 1% 0603\n", encoding="utf-8")
    logged = []
    (it,) = L.run(bom, out=tmp_path / "out", offline=True, cache=tmp_path / "cache", log=logged.append, sources=["store"])
    assert any("only source" in str(m) for m in logged), logged
    assert it["source"]["footprint"], it["source"]                       # something was built


def test_an_unknown_source_is_still_refused():
    for bad in ({"sources": {"order": ["shop"]}}, {"sources": {"order": ["kicad", "stores"]}}):
        try:
            RU.load(bad)
        except RU.RulesError as e:
            assert "sources.order" in str(e) and "store" not in str(e).split("sources are")[-1], e
        else:
            raise AssertionError(f"{bad} loaded")


def test_what_an_old_part_owes_the_store():
    built = {"name": "R1", "source": {"symbol": "kicad:Device:R", "footprint": f"store:{KID}@r3"},
             "store": {"footprint": "kicad:Resistor_SMD:R_0603_1608Metric", "key": "YAGEO|RC0603", "key_id": KID,
                       "rev": 3, "level": "confirmed"}}
    assert LS.depends(built) == [{"kind": "built", "key_id": KID, "rev": 3, "halves": ["footprint"]}]
    assert LS.holds(built) == [LS.GONE]
    assert LS.item_origin(built, "footprint") == "kicad:Resistor_SMD:R_0603_1608Metric"   # the KiCad credit stays
    assert LS.item_origin(built, "symbol") == "kicad:Device:R"
    lifted = {"name": "U1", "source": {"symbol": "datasheet:https://x.example/a.pdf",
                                       "footprint": "datasheet:https://x.example/a.pdf"},
              "store_check": {"result": "agreed", "key_id": KID, "rev": 1,
                              "lifted": ["datasheet reader output (footprint, symbol): compare with the PDF"]}}
    assert LS.holds(lifted) == ["datasheet reader output (footprint, symbol): compare with the PDF", LS.GONE_LIFTED]
    revoked = dict(lifted, store_check=dict(lifted["store_check"], revoked="withdrawn"))   # holds already back
    disagreed = dict(lifted, store_check={"result": "disagreed", "key_id": KID, "rev": 1, "differ": ["pads"]})
    for item in (revoked, disagreed, {"name": "C1", "source": {"symbol": "kicad:Device:C",
                                                              "footprint": "standard:C_0402_1005Metric"}},
                 {}, {"source": "not a table"}, {"store": "junk", "store_check": ["junk"]}):
        assert LS.depends(item) == [] and LS.holds(item) == [], item
    # a librarian state record names the source on each half
    st = {"symbol": {"source": f"store:{KID}@r2"}, "footprint": {"source": "kicad:Package_SO:SOIC-8"}}
    assert LS.holds(st) == [LS.GONE]


def test_the_release_check_holds_a_part_an_older_ecadlib_built_from_the_store():
    item = {"name": "R1", "source": {"symbol": "kicad:Device:R", "footprint": f"store:{KID}@r3"},
            "verify": ["something else"]}
    assert RC.doubts(item) == ["something else", LS.GONE]
    assert RC.doubts(dict(item, verify=[LS.GONE])) == [LS.GONE]                 # (the librarian wrote it already)
    plain = {"name": "R2", "source": {"symbol": "kicad:Device:R", "footprint": "kicad:Resistor_SMD:R_0603_1608Metric"},
             "verify": []}
    assert RC.doubts(plain) == []
    with tempfile.TemporaryDirectory() as d:                  # every publisher: the same hold, even on a `ready` item
        why = RC.publish_problems(dict(item, status="ready"), d, RU.load({}), policy={})
        assert f"verify: {LS.GONE}" in why, why


def test_the_librarian_holds_an_old_store_part_and_replaces_the_older_wording():
    from ecadlib import librarian as L
    st = {"symbol": {"source": "kicad:Device:R"}, "footprint": {"source": f"store:{KID}@r1"},
          "verify": ["a hold of its own", OFF_TEXT], "store_unchecked": [OFF_TEXT]}
    L.store_holds(st)
    assert st["verify"] == ["a hold of its own", LS.GONE] and st["store_unchecked"] == [LS.GONE], st
    L.store_holds(st)                                         # every run: the same, never piled up
    assert st["verify"] == ["a hold of its own", LS.GONE] and st["store_unchecked"] == [LS.GONE], st
    plain = {"symbol": {"source": "kicad:Device:R"}, "footprint": {"source": "standard:R_0603_1608Metric"},
             "verify": []}
    L.store_holds(plain)
    assert plain == {"symbol": {"source": "kicad:Device:R"}, "footprint": {"source": "standard:R_0603_1608Metric"},
                     "verify": []}
    allowed = dict(st, verify=["a hold of its own", LS.GONE, "datasheet reader output (x): look"])
    allowed["store_check"] = {"result": "agreed", "key_id": KID, "rev": 1,
                              "lifted": ["datasheet reader output (x): look"]}
    L.store_holds(allowed)                                    # a lifted hold already there stays where it is
    assert allowed["verify"] == ["a hold of its own", "datasheet reader output (x): look", LS.GONE,
                                 LS.GONE_LIFTED], allowed["verify"]
    assert allowed["store_unchecked"] == [LS.GONE, LS.GONE_LIFTED]


@lite
def test_a_librarian_run_on_an_old_folder_and_old_settings(tmp_path):
    """An older order that names the store, an old [store] section and a part the old librarian_state.json says came
    from a store record: the run goes on without the store, says so once, and holds that part."""
    from ecadlib import librarian as L
    bom = tmp_path / "bom.csv"
    bom.write_text("Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description\n"
                   "R1,1,10k,0603,Yageo,RC0603FR-0710KL,RES 10k 1% 0603\n", encoding="utf-8")
    out, logged = tmp_path / "out", []
    rules = {"store": {"url": "https://raw.githubusercontent.com/someone/parts/main"},
             "sources": {"order": ["store", "standard"]}}
    items = L.run(bom, out=out, offline=True, cache=tmp_path / "cache", rules=rules, log=logged.append)
    said = [m for m in logged if str(m).startswith("  store:")]
    assert len(said) == 2 and all(RU.STORE_GONE in m for m in said), said
    (it,) = items
    assert it["source"]["footprint"].startswith("standard:") and "store" not in it, it["source"]
    assert LS.GONE not in " ".join(it.get("hold_reasons") or []), it.get("hold_reasons")
    # what an older ecadlib with the store on would have left: the footprint built from a record
    state_f = out / "librarian_state.json"
    state = json.loads(state_f.read_text(encoding="utf-8"))
    st = state[it["name"]]
    st["footprint"]["origin"] = st["footprint"]["source"]
    st["footprint"]["source"] = f"store:{KID}@r2"
    st["footprint"]["store_key"] = "YAGEO|RC0603FR-0710KL"
    st["store"] = {"key": "YAGEO|RC0603FR-0710KL", "key_id": KID, "rev": 2, "level": "confirmed", "sha256": "0" * 64}
    state_f.write_text(json.dumps(state), encoding="utf-8")
    logged.clear()
    (it,) = L.run(bom, out=out, offline=True, cache=tmp_path / "cache", rules=rules, log=logged.append,
                  sources=["store", "standard"])
    assert it["status"] == "held" and f"verify: {LS.GONE}" in it["hold_reasons"], it.get("hold_reasons")
    assert it["store"]["footprint"] == st["footprint"]["origin"] and it["store"]["key_id"] == KID, it.get("store")
    assert M.explain(f"verify: {LS.GONE}")["code"] == "store.removed"
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    assert plan[0]["status"] == "held"


def test_an_mcp_client_that_names_the_store_gets_a_clear_error():
    from ecadlib import mcp_server as MS
    from ecadlib.app import Workspace
    tool = lambda n: next(t for t in MS.TOOLS if t["name"] == n)
    assert "'store' is not one of" in MS._arg_errors(tool("librarian_run"), {"bom": "x.csv", "sources": ["store", "kicad"]})
    assert "'store' is not one of" in MS._arg_errors(tool("librarian_run"), {"bom": "x.csv", "sources": "store,kicad"})
    assert "'store' is not one of" in MS._arg_errors(tool("upkeep_run"), {"bom": "x.csv", "checks": ["store"]})
    with tempfile.TemporaryDirectory() as d:
        out = MS.handle(Workspace(d), {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                       "params": {"name": "librarian_run",
                                                  "arguments": {"bom": "x.csv", "sources": ["store"]}}})
        res = out["result"]
        assert res.get("isError") and "'store' is not one of" in json.dumps(res), out


@lite
def test_upkeep_says_the_store_check_is_gone(tmp_path):
    from ecadlib import upkeep as UK
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps([{"name": "R1", "source": {"symbol": "kicad:Device:R", "footprint": f"store:{KID}@r1"}}]),
                    encoding="utf-8")
    ctx = lambda: UK.Ctx(offline=True, cache=tmp_path / "cache", env={})
    for checks in (["store"], ["changes"], ["store", "changes", "store"]):   # named, or found in the plan: one
        rep = UK.run(str(plan), checks, tmp_path / "state", tmp_path / "upkeep", rules={}, ctx=ctx(), save=False)
        secs = [s for s in rep["checks"] if s["check"] == "store"]          # skipped section with a note
        assert len(secs) == 1 and secs[0]["status"] == "skipped" and "2026-12-15" in secs[0]["reason"], rep["checks"]
        assert rep["exit_code"] != 2 or any(s["status"] == "error" and s["check"] != "store" for s in rep["checks"])
    plain = tmp_path / "plain.json"
    plain.write_text(json.dumps([{"name": "R2", "source": {"symbol": "kicad:Device:R"}}]), encoding="utf-8")
    rep = UK.run(str(plain), ["changes"], tmp_path / "state2", tmp_path / "upkeep2", rules={}, ctx=ctx(), save=False)
    assert not [s for s in rep["checks"] if s["check"] == "store"]
    try:
        UK.run(str(plain), ["stores"], tmp_path / "state3", tmp_path / "upkeep3", rules={}, ctx=ctx(), save=False)
    except ValueError as e:
        assert "unknown check" in str(e) and "store" not in str(e).split("choose from")[-1]
    else:
        raise AssertionError("an unknown check ran")


def test_the_store_commands_say_they_were_removed():
    import contextlib, io
    from ecadlib import cli
    for cmd in ("store", "store-repo"):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            assert cli.main([cmd, "status"]) == 2
        assert "removed from ecadlib on 2026-12-15" in err.getvalue(), err.getvalue()


def test_every_note_an_older_ecadlib_wrote_about_the_store_still_has_a_sentence():
    old = ["verify: shared store: the store's record ACME|DSPART1 r1 (checked) has other pads than this build "
           "(symbol datasheet, footprint datasheet): compare both with the datasheet",
           "verify: shared store record ACME|RC0603-10K r1 was withdrawn from the store (pad 1 too small): this part "
           "was built from it; build it again",
           "verify: shared store record ACME|RC0603-10K r2 is disputed (someone reported a difference)",
           "verify: shared store record ACME|RC0603-10K r1: withdrawals could not be checked for more than 30 days",
           f"verify: {OFF_TEXT}",
           "verify: this part was released because a shared store record agreed with it, and the shared store is "
           "switched off, so withdrawals cannot be checked: the holds it lifted are back",
           "verify: footprint: the BOM names R_1206_3216Metric but the shared store's record ACME|RC0603-10K r1 is "
           "R_0603_1608Metric: check which package the part has",
           "shared store: matched NE555DR without a maker",
           f"verify: {LS.GONE}", f"verify: {LS.GONE_LIFTED}"]
    for raw in old:
        e = M.explain(raw)
        assert e["code"] == "store.removed", (raw, e)
        assert "?" not in e["text"] and "{" not in e["text"], e
