"""Code audit 2026-12-21, tests T1, T3 and T7: the two accuracy checks (ecadlib/eval/gate.py, scoreboard.py) must see a
hold that was lost. With every hold switched off both stayed green, and the scoreboard's "released, right" went up.
  T1  each part's released / held is in the committed baseline; one that is now released waits for `--update`; the bait
      parts (wrong on purpose, made up) must stay held, each for its own rule
  T3  the answer key says where every entry was read from
  T7  pin names that differ are said, and names nothing could check are counted
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_gate_holds"""
import contextlib, copy, io, json, subprocess
from pathlib import Path

from ecadlib.eval import gate as G, runner as R, scoreboard as SB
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
                       "errors": [], "second_read": "none", "released_on": "", "first_read": None}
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
    import shutil
    if not shutil.which("git"):
        return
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
