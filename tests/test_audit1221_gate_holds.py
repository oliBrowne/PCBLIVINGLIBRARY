"""Code audit 2026-12-21, tests T1, T3 and T7: the two accuracy checks (ecadlib/eval/gate.py, scoreboard.py) must see a
hold that was lost. With every hold switched off both stayed green, and the scoreboard's "released, right" went up.
  T1  each part's released / held is in the committed baseline; one that is now released waits for `--update`; the bait
      parts (wrong on purpose, made up) must stay held, each for its own rule
  T3  the answer key says where every entry was read from
  T7  pin names that differ are said, and names nothing could check are counted
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_gate_holds"""
import contextlib, copy, inspect, io, json, re, subprocess, tempfile
from pathlib import Path
from unittest import mock

from ecadlib import datasheet as D, librarian as L, pin_sources as PS, release_check as RC
from ecadlib.eval import bait as B, gate as G, runner as R, score as S, scoreboard as SB
from tests.fixtures_lite import lite


# ---------------------------------------------------------------- T1 a: the gate knows who was held
def _row(i, status, ok=True):
    return {"id": i, "family": i.split("-")[0], "mpn": i, "pass": ok, "source": "datasheet" if ok else "none", "errors": [],
            "fields": {}, "tokens_in": 0, "tokens_out": 0, "usd": 0.0, "tried": [], "status": status, "defect_holds": []}


def _gate_rep(**status):
    rows = [_row(i.replace("_", "-"), s) for i, s in status.items()]
    return {"meta": {"set": "kicad-v1", "set_version": 1, "sources": G.SOURCES, "wall_s": 1.0, "network_requests": 0},
            "summary": R.summarize(rows), "cases": rows}


def _printed(fn, *a, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        fn(*a, **kw)
    return out.getvalue()


def test_a_case_that_is_now_released_fails_the_gate_until_the_baseline_is_updated():
    was = _gate_rep(qfn_A="held", qfn_B="held", chip_C="ready")
    base = G.baseline(was)
    assert base["status"] == {"qfn-A": "held", "qfn-B": "held", "chip-C": "ready"}
    assert G.check(was, base)["ok"]
    now = _gate_rep(qfn_A="ready", qfn_B="held", chip_C="ready")
    res = G.check(now, base)
    assert not res["ok"] and res["newly_released"] == ["qfn-A"], res
    p, = res["problems"]                                  # what happened, which part, and what to do: in one line
    assert p.startswith("1 part that a person had to check is now released: qfn-A"), p
    assert "`python -m ecadlib eval gate --update`" in p and "commit" in p, p
    assert G.check(now, G.baseline(now))["ok"]            # --update: the change is then a line of the pull request
    two = G.check(_gate_rep(qfn_A="ready", qfn_B="ready", chip_C="ready"), base)["problems"][0]
    assert two.startswith("2 parts that a person had to check are now released: qfn-A, qfn-B"), two


def test_a_case_that_is_now_held_is_said_and_passes():
    base = G.baseline(_gate_rep(qfn_A="held", chip_C="ready"))
    now = _gate_rep(qfn_A="held", chip_C="held")
    res = G.check(now, base)
    assert res["ok"] and res["newly_held"] == ["chip-C"] and "chip-C" in res["text"] and "--update" in res["text"], res["text"]
    assert "chip-C" in _printed(G.print_result, now, base, res)


def test_a_case_that_is_gone_fails_the_gate_and_a_new_one_is_called_new():
    base = G.baseline(dict(_gate_rep(), cases=(rows := [_row("qfn-A", "held", ok=False), _row("chip-C", "ready")]),
                           summary=R.summarize(rows)))
    gone = G.check(dict(_gate_rep(), cases=rows[1:], summary=R.summarize(rows)), base)       # (it fails in the baseline too)
    assert not gone["ok"] and gone["problems"] == ["qfn-A: in the baseline, missing from this run"], gone["problems"]
    new = G.check(dict(_gate_rep(), cases=rows + [_row("chip-D", "ready")], summary=R.summarize(rows)), base)
    assert not new["ok"] and "chip-D (new part)" in new["problems"][0], new["problems"]


def test_a_baseline_without_the_list_is_not_a_pass():
    base = G.baseline(_gate_rep(qfn_A="held", chip_C="ready"))
    del base["status"]                                    # the file as it was before the list
    res = G.check(_gate_rep(qfn_A="held", chip_C="ready"), base)
    assert not res["ok"] and res["newly_released"] == ["chip-C"], res


def test_the_gates_first_line_says_how_many_are_released_and_how_many_held():
    rep = _gate_rep(qfn_A="held", qfn_B="held", chip_C="ready")
    res = G.check(rep, G.baseline(rep))
    for first in (res["text"].splitlines()[0], _printed(G.print_result, rep, G.baseline(rep), res).splitlines()[0]):
        assert "1 released, 2 held" in first, first


def test_the_committed_gate_baseline_names_every_case_released_or_held():
    b = json.loads(G.baseline_path().read_text(encoding="utf-8"))
    cases = {c["id"] for c in R.load_set("kicad-v1")["cases"]}
    assert set(b["status"]) == cases and set(b["status"].values()) == {"ready", "held"}
    assert G.baseline_path().read_text(encoding="utf-8") == G.dumps(b)      # written by --update, not by hand


# ---------------------------------------------------------------- T1 b: so does the scoreboard
def _sb_rep(**outcomes):
    return {"parts": [{"ref": ref, "mpn": ref, "outcome": oc, "released": oc.startswith("released_"),
                       "right": oc.endswith("right") if oc not in ("not_built", "unscored") else None,
                       "errors": [], "second_read": "none", "released_on": "", "first_read": None, "read": False, "holds": [],
                       "right_by": "", "source": "standard", "truth": {"footprint": "kicad"}, "parser_load": ""}
                      for ref, oc in outcomes.items()], "meta": {"set": "t"}}


def test_a_part_that_is_now_released_fails_the_scoreboard_until_the_baseline_is_updated():
    base = SB.baseline(_sb_rep(U1="held_right", U2="held_wrong", U3="not_built", D1="released_right"))
    same = SB.check(_sb_rep(U1="held_right", U2="held_wrong", U3="not_built", D1="released_right"), base)
    assert same["ok"] and not same["changes"], same
    now = _sb_rep(U1="released_right", U2="held_wrong", U3="released_right", D1="released_right")
    res = SB.check(now, base)
    assert not res["ok"] and len(res["problems"]) == 1, res
    p = res["problems"][0]
    assert p.startswith("2 parts that a person had to check are now released: U1 ") and " U3 " in p, p
    assert "`python -m ecadlib eval scoreboard --update`" in p and "commit" in p, p
    assert SB.check(now, SB.baseline(now))["ok"]
    held = SB.check(_sb_rep(U1="held_right", U2="held_wrong", U3="not_built", D1="held_right"), base)
    assert held["ok"] and "D1" in held["changes"][0], held          # holding more is a change, not a failure


def test_a_part_with_no_answer_key_that_is_now_released_is_seen_too():
    rep = _sb_rep(U13="unscored")
    base = SB.baseline(rep)
    now = copy.deepcopy(rep)
    now["parts"][0]["released"] = True                    # its outcome says "built, no truth" either way
    res = SB.check(now, base)
    assert not res["ok"] and "U13" in res["problems"][0], res


def test_a_part_or_a_bait_that_is_gone_fails_the_scoreboard_until_the_baseline_is_updated():
    rep = dict(_sb_rep(U1="held_right", D1="released_right"), bait=[
        {"ref": "U901", "mpn": "BAIT-01", "bait": "a", "rule": "a rule", "released": False, "own_reason": True, "holds": []}])
    base = SB.baseline(rep)
    assert SB.check(rep, base)["ok"]
    for less in (dict(rep, parts=rep["parts"][:1]), dict(rep, bait=[]), dict(rep, parts=[])):
        res = SB.check(less, base)
        assert not res["ok"] and all("in the baseline, not in this run" in p for p in res["problems"]), res
        assert SB.check(less, SB.baseline(less))["ok"]


# ---------------------------------------------------------------- T1 c: parts that are wrong on purpose stay held
def _baits(wrong=True):
    with tempfile.TemporaryDirectory(prefix="ecadlib-test-bait-") as d:
        return B.run(Path(d), wrong)


def test_the_baits_can_be_built_twice_in_one_folder():
    """`ecadlib eval scoreboard -o DIR` run again: the passes A and B start their folders afresh, and so do the baits."""
    with tempfile.TemporaryDirectory(prefix="ecadlib-test-bait-") as d:
        first = B.run(Path(d) / "bait")
        (Path(d) / "bait" / "left over.txt").write_text("x", encoding="utf-8")
        assert B.run(Path(d) / "bait") == first
        assert not (Path(d) / "bait" / "left over.txt").exists()


def test_the_benchmarks_reader_takes_every_argument_of_the_reader_it_replaces():
    """One that misses a new argument stops with a TypeError in every benchmark run, which holds each part read (2026-12-23:
    the look at the drawing of the pads)."""
    for name, f in vars(R.EvalReader).items():
        base = getattr(D.Reader, name, None)
        if inspect.isfunction(f) and inspect.isfunction(base) and name != "__init__":
            less = set(inspect.signature(base).parameters) - set(inspect.signature(f).parameters)
            assert not less, (name, less)


def test_every_bait_is_held_for_what_is_wrong_with_it():
    rows = _baits()
    assert not B.problems(rows), "\n".join(B.problems(rows))
    assert B.headline(rows) == f"bait held {len(rows)} of {len(rows)}" and len(rows) == len(B.BAITS)
    listed = json.loads(SB.baseline_path().read_text(encoding="utf-8"))["baits"]
    assert listed == sorted(b["name"] for b in B.BAITS), "python -m ecadlib eval scoreboard --update, and commit the file"
    # nothing else holds it, so it goes out as soon as its rule is lost. The other three would be held for another
    # reason still: for those the check asks for their own
    more = {r["bait"] for r in rows if len(r["holds"]) > 1 and not r["holds"][0].startswith("files: no ")}
    assert more == {"pin names exchanged", "pins nobody confirmed", "overlapping pads"}, more


def test_every_baits_right_twin_is_released():
    rows = _baits(wrong=False)
    held = {r["bait"]: r for r in rows if not r["released"]}
    # EasyEDA is the one source that can give a finished land with two pads on top of each other (a read of one is not
    # built), and what it gives waits for a person anyway: the twin is held for that and not for its pads
    assert set(held) == {"overlapping pads"}, {k: r["holds"] for k, r in held.items()}
    h, = held["overlapping pads"]["holds"]
    assert "conversion: check pads and pins" in h and not held["overlapping pads"]["own_reason"], h


def test_the_exchanged_names_are_held_by_the_pin_table_alone():
    """The two reads agree and so does the look at the pin drawing: a pin table that says otherwise and is then taken for
    "no pin table" lets the part out."""
    real = PS.check_pdf

    def blind(*a, **kw):
        v = real(*a, **kw)
        return dict(v, status="unchecked", doubt=None) if v.get("status") == "disagreed" or v.get("doubt") else v
    with mock.patch.object(B, "BAITS", [b for b in B.BAITS if b["name"] == "pin names exchanged"]):
        assert not _baits()[0]["released"]
        with mock.patch.object(PS, "check_pdf", blind):
            assert _baits()[0]["released"]


def test_a_hold_that_is_lost_fails_the_scoreboard():
    lost = ("package only in the BOM", "BOM names another package", "overlapping pads", "clockwise pads")
    with mock.patch.object(B, "BAITS", [b for b in B.BAITS if b["name"] in lost]), \
            mock.patch.object(L, "package_unconfirmed", lambda *a, **kw: None), \
            mock.patch.object(L, "read_land_clash", lambda *a, **kw: None), \
            mock.patch.object(RC, "_same_net", lambda *a: True):
        rows = _baits()
    by = {r["bait"]: r for r in rows}
    assert by["package only in the BOM"]["released"], rows
    for name in ("BOM names another package", "overlapping pads"):     # the maker's drawing holds the one, EasyEDA's hold the other
        assert not by[name]["released"] and not by[name]["own_reason"], rows
    assert B.headline(rows) == "bait held 3 of 4"
    rep = dict(_sb_rep(U1="held_right"), bait=rows)
    res = SB.check(rep, SB.baseline(rep))                 # (its own baseline: `--update` does not take a lost hold)
    assert not res["ok"] and len(res["problems"]) == 3, res["problems"]
    assert [p.split(" is ")[0].split("(")[1].rstrip(")") for p in res["problems"]] == list(lost[:3]), res["problems"]
    one = dict(rep, bait=[by["clockwise pads"]])
    assert SB.check(one, SB.baseline(one))["ok"]


@lite
def test_the_scoreboards_first_line_says_how_many_baits_are_held(tmp_path):
    row = lambda ref, out: {"ref": ref, "mpn": ref, "bait": f"bait {ref}", "rule": "a rule", "released": out,
                            "own_reason": not out, "holds": [] if out else ["verify: a rule"]}
    rep = _sb_rep(U1="held_right")
    rep.update(totals=SB.totals(rep["parts"]), bait=[row("U901", False), row("D902", False)],
               meta={"set": "t", "wall_s": 1.0, "network_requests": 0, "pdfs": []})
    argv = ["--baseline", str(tmp_path / "b.json")]
    code = []
    with mock.patch.object(SB, "run", lambda *a, **kw: rep):
        assert _printed(lambda: code.append(SB.main(argv + ["--update"]))).startswith("bait held 2 of 2\n") and code == [0]
        rep["bait"][1] = row("D902", True)
        for more in ([], ["--update"]):
            said = _printed(lambda: code.append(SB.main(argv + more)))
            assert said.startswith("bait held 1 of 2\n") and "D902 D902 (bait D902) is RELEASED" in said, said
    assert code == [0, 1, 1], code


def test_no_bait_says_anything_about_a_real_part():
    for p in B.parts_of():
        if p["kind"] == "R":                              # a real number (its code is what is read), a made-up BOM line
            assert not p["read"] and not p["sheet"], p["mpn"]
        else:
            assert "BAIT" in p["mpn"] and p["maker"] == B.MAKER == "Made-up maker", p["mpn"]
        assert not p["sheet"] or "made up: not a real part" in p["sheet"][0], p["sheet"]
    with tempfile.TemporaryDirectory() as d:
        bom = (B.write(B.parts_of(), Path(d)) / "bom.csv").read_text(encoding="utf-8").splitlines()
    assert len(bom) == len(B.BAITS) + 1 and all("(made up)" in ln for ln in bom[1:]), bom


# ---------------------------------------------------------------- two pull requests, two parts, no conflict
def _merge(d, text, one, two):
    """Two branches that each change the file their way, merged by git itself -> (merged without a conflict, the text)."""
    f = d / "b.json"
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(d), *a],
                                    capture_output=True, text=True)
    git("init", "-q")
    f.write_text(text, encoding="utf-8")
    git("add", "."), git("commit", "-qm", "base"), git("branch", "two"), git("checkout", "-qb", "one")
    f.write_text(one, encoding="utf-8")
    git("commit", "-qam", "one"), git("checkout", "-q", "two")
    f.write_text(two, encoding="utf-8")
    git("commit", "-qam", "two")
    return git("merge", "one", "-m", "m").returncode == 0, f.read_text(encoding="utf-8")


@lite
def test_two_pull_requests_that_release_neighbours_in_the_list_merge(tmp_path):
    b = json.loads(G.baseline_path().read_text(encoding="utf-8"))
    held = [i for i in sorted(b["status"]) if b["status"][i] == "held"]
    x, y = next((p, q) for p, q in zip(sorted(b["status"]), sorted(b["status"])[1:]) if p in held and q in held)
    change = lambda *ids: G.dumps(dict(b, status={**b["status"], **{i: "ready" for i in ids}}))
    (tmp_path / "gate").mkdir()
    ok, got = _merge(tmp_path / "gate", G.dumps(b), change(x), change(y))
    assert ok and got == change(x, y), got[:300]
    s = json.loads(SB.baseline_path().read_text(encoding="utf-8"))
    refs = sorted(s["parts"])
    p, q = next((p, q) for p, q in zip(refs, refs[1:]) if not s["parts"][p]["released"] and not s["parts"][q]["released"])

    def released(*ids):
        t = copy.deepcopy(s)
        for i in ids:
            t["parts"][i].update(released=True, outcome="released_right", released_on="agreeing reads")
        return SB.dumps(t)
    (tmp_path / "sb").mkdir()
    ok, got = _merge(tmp_path / "sb", SB.dumps(s), released(p), released(q))
    assert ok and got == released(p, q), got[:300]


# ---------------------------------------------------------------- T3: the answer key
def test_the_answer_key_says_where_every_entry_was_read():
    parts = SB.load()["truth"]["parts"]
    for ref, t in parts.items():
        assert "not checked" not in json.dumps(t).lower(), (ref, t.get("note"))      # a guess is no truth: none, with the reason
        for what, said in (("footprint", t.get("note")), ("symbol", t.get("note")), ("maker_land", (t.get("maker_land") or {}).get("source"))):
            if str((t.get(what) or {}).get("truth", "")).startswith("unverified"):
                assert re.search(r"\bpages? \d+", said or ""), f"{ref}: the {what} is not KiCad's, and no page is named: {said}"
    assert parts["J2"]["footprint"]["truth"] == "unverified"


def _score_item(truth, pads, pins):
    mine = {"pads": pads, "courtyard": [], "layers": {"no_copper": [], "no_mask": [], "stray_copper": 0}}
    with mock.patch.object(SB, "built_footprint", lambda lib, item: (Path("x.kicad_mod"), mine)), \
            mock.patch.object(SB, "built_pins", lambda lib, item: pins):
        return SB.score_item(Path("."), {}, truth)


def test_the_right_angle_connector_is_right_on_its_own_land_and_wrong_on_the_vertical_ones():
    t = SB.load()["truth"]["parts"]["J2"]                 # DF13-6P-1.25H: H is Hirose's right-angle SMT header
    row = lambda y, w, h, drill=0.0: [[str(i + 1), 1.25 * i, y, w, h, drill] for i in range(6)]
    pins = [(str(i), str(i)) for i in range(1, 7)]
    smt = row(3.3, 0.7, 1.8) + [["MP", x, 0.0, 1.6, 2.2, 0.0] for x in (3.125 - 5.475, 3.125 + 5.475)]
    assert SB.outcome(_score_item(t, smt, pins + [("MP", "MP")]), True) == "released_right"
    assert SB.outcome(_score_item(t, row(0.0, 0.9, 1.4, 0.6), pins), True) == "released_wrong"               # KiCad's DF13-06P-1.25DSA
    mirrored = [[str(7 - int(n)) if n != "MP" else n, *at] for n, *at in smt]
    assert SB.outcome(_score_item(t, mirrored, pins + [("MP", "MP")]), True) == "released_wrong"
    with open(SB.load()["bom"], encoding="utf-8") as f:
        line, = [ln for ln in f if ln.startswith("J2,")]
    assert "right-angle" in line and "SMT" in line and "through-hole" not in line, line


# ---------------------------------------------------------------- T7: "right" says what it leaves open about the names
KICAD = [(str(i), n) for i, n in enumerate("VIN GND EN FB SW BOOT SS PG COMP RT".split(), 1)]


def _names(ours, kicad):
    fields = S.score_symbol(ours, kicad)
    return S.verdict(fields), S.names_words(*map(len, S.names_open(fields))), S.names_open(fields)


def test_right_says_how_many_names_differ_and_how_many_nothing_checked():
    assert _names(KICAD, KICAD) == (True, "", ([], []))
    two = [(n, nm + "_X9" if n in ("3", "4") else nm) for n, nm in KICAD]                # 2 of 10 invented: right, as before
    ok, words, (differ, _) = _names(two, KICAD)
    assert ok and words == ", 2 names differ" and differ == ["3: 'EN_X9' vs 'EN'", "4: 'FB_X9' vs 'FB'"], differ
    ok, words, _ = _names([(n, nm + "_X9" if n in ("3", "4", "5") else nm) for n, nm in KICAD], KICAD)
    assert not ok and words == ", 3 names differ"                                        # the rule itself is unchanged
    swap = dict(KICAD, **{"1": "GND", "2": "VIN"})
    assert not _names(list(swap.items()), KICAD)[0]
    unnamed = [(n, "~" if n in ("3", "4") else nm) for n, nm in KICAD]                   # KiCad leaves pins 3 and 4 unnamed
    assert _names(KICAD, unnamed) == (True, ", 2 names not checked", ([], ["3", "4"]))
    connector = [(str(i), f"Pin_{i}") for i in range(1, 4)]                              # and here every pin
    assert _names([("1", "WRONG"), ("2", "Pin_2"), ("3", "3")], connector) == (True, ", 1 name not checked", ([], ["1"]))
    assert _names(connector, connector) == (True, "", ([], []))


def test_a_name_the_datasheet_itself_gives_is_not_left_open():
    fields = S.score_symbol([(n, nm + "_X9" if n in ("3", "4") else nm) for n, nm in KICAD], KICAD)
    for how in ("printed", "joined"):                     # runner.printed_names keeps the pins it found in the datasheet
        kept = dict(fields, symbol_names=dict(fields["symbol_names"], **{how: ["3"]}))
        assert S.names_open(kept)[0] == ["4: 'FB_X9' vs 'FB'"], kept


def test_the_reports_say_it_beside_right():
    rows = [_row("qfn-A", "ready"), _row("qfn-B", "held"), _row("qfn-C", "held", ok=False)]
    for r, open_ in zip(rows, ({"differ": ["3: 'X' vs 'EN'"]}, {}, {"differ": ["1: 'X' vs 'Y'"]})):
        r["fields"] = {"symbol_pins": {"ok": True, "error": "", **({"names_not_checked": ["7", "8"]} if r["id"] == "qfn-B" else {})},
                       "symbol_names": {"ok": r["pass"], "error": "", **open_}}
    s = R.summarize(rows)
    assert s["pin_names"] == {"differ": {"qfn-A": 1}, "not_checked": {"qfn-B": 2}}, s    # (a wrong part says it in its error)
    line = R.names_line(s)
    assert line == ("Pin names of right parts that differ from KiCad's (up to 20 % of a part's names may): 1 in 1 part. "
                    "Pin names of right parts on pins KiCad leaves unnamed (not checked): 2 in 1 part."), line
    rep = dict(_gate_rep(qfn_A="ready"), summary=R.summarize(rows))
    base = G.baseline(rep)
    assert line in _printed(G.print_result, rep, base, G.check(rep, base))
    sb = _sb_rep(U1="released_right", U2="released_right", U3="held_wrong")
    for r, d, u in zip(sb["parts"], (["3: 'X' vs 'EN'"] * 2, [], ["x"]), ([], ["7"], [])):
        r.update(names_differ=d, names_not_checked=u)
    text = SB.table(sb)
    assert "released, right, 2 names differ" in text and "released, right, 1 name not checked" in text, text
    assert "held, read wrong  " in text, text


def test_the_scoreboard_keeps_the_names_of_every_scored_part():
    t = {"footprint": {"truth": "none"}, "symbol": {"truth": "kicad", "pins": KICAD}}
    sc = _score_item(t, [], [(n, "X" if n == "3" else nm) for n, nm in KICAD])
    assert sc["right"] and S.names_open(sc["fields"]) == (["3: 'X' vs 'EN'"], []), sc
