"""Weekly upkeep (offline: every distributor, GitLab and Altium 365 answer here is a FAKE; nothing real is called).
Run:  python3 -m tests.test_upkeep"""
import copy, json, os, tempfile
from pathlib import Path

from ecadlib import cli, mcp_server as M, upkeep as UK
from ecadlib.app import Workspace
from tests import sourcing_fixtures as TS, test_upstream as TU
from tests.fixtures_lite import skip

NOW1, NOW2, NOW3 = "2026-10-05T06:23:00+00:00", "2026-10-12T06:23:00+00:00", "2026-10-19T06:23:00+00:00"
CREDS = {"NEXAR_SUPPLY_TOKEN": "t"}


class World:
    """Distributor fakes (Nexar Supply + JLCPCB shapes from test_sourcing) whose answers a test can change between runs."""
    def __init__(self):
        self.nexar, self.jlc = copy.deepcopy(TS.NEXAR), copy.deepcopy(TS.JLC)

    def route(self, method, url, body):
        if "identity.nexar.com" in url:
            return 200, {"access_token": "tok"}
        b = json.loads(body) if body else {}
        if "api.nexar.com/graphql" in url and "supSearchMpn" in b["query"]:
            p = self.nexar.get(b["variables"]["q"])
            return 200, {"data": {"supSearchMpn": {"hits": int(bool(p)), "results": [{"part": p}] if p else []}}}
        if "jlcpcb.com" in url:
            it = self.jlc.get(b["keyword"])
            return 200, {"data": {"componentPageInfo": {"list": [it] if it else []}}}
        return 0, "no route"

    def ctx(self, env=CREDS, **kw):
        return UK.Ctx(http=TS.Router(self.route), env=dict(env), **kw)

    def lifecycle(self, mpn, word):
        for s in self.nexar[mpn]["specs"]:
            if s["attribute"]["shortname"] == "lifecyclestatus":
                s["displayValue"] = s["value"] = word


def kinds(rep, check):
    s = next(s for s in rep["checks"] if s["check"] == check)
    return sorted((c["kind"], c["item"]) for c in s["changes"])


def section(rep, check):
    return next(s for s in rep["checks"] if s["check"] == check)


def test_lifecycle_reports_only_new_changes_and_cut_sourcing_check_is_skipped():
    with tempfile.TemporaryDirectory() as d:
        bom = Path(d) / "bom.csv"
        bom.write_text(TS.BOM)
        w, st, out = World(), Path(d) / "state", Path(d) / "upkeep"
        go = lambda now: UK.run(bom, ["lifecycle", "sourcing"], st, out, ctx=w.ctx(), now=now)
        r1 = go(NOW1)
        assert section(r1, "lifecycle")["status"] == "ok", r1
        assert section(r1, "sourcing")["status"] == "skipped" and "removed" in section(r1, "sourcing")["reason"], r1
        assert ("new risky part", "CH340C") in kinds(r1, "lifecycle"), kinds(r1, "lifecycle")
        assert r1["exit_code"] == 1 and (st / "lifecycle_state.json").exists() and not (st / "sourcing_state.json").exists()

        r2 = go(NOW2)                                                     # same answers: nothing new
        assert r2["new_changes"] == 0 and r2["exit_code"] == 0, [s["changes"] for s in r2["checks"]]
        assert "Nothing new since the last run." in out.with_suffix(".md").read_text()
        assert r2["previous_run"] == NOW1

        w.lifecycle("0603WAF1002T5E", "Obsolete")                        # EOL transition
        r3 = go(NOW3)
        assert kinds(r3, "lifecycle") == [("EOL", "0603WAF1002T5E")], kinds(r3, "lifecycle")
        lc = section(r3, "lifecycle")["changes"][0]
        assert lc["was"].startswith("Active") and lc["now"].startswith("Obsolete")
        md = out.with_suffix(".md").read_text()
        assert "## Lifecycle" in md and "| EOL | 0603WAF1002T5E |" in md
        js = json.loads(out.with_suffix(".json").read_text())
        assert js["new_changes"] == 1 and js["exit_code"] == 1 and all("_state" not in s for s in js["checks"])

        r4 = go(NOW3)
        assert r4["new_changes"] == 0 and r4["exit_code"] == 0


def test_missing_credentials_skip_checks_not_fail():
    with tempfile.TemporaryDirectory() as d:
        bom = Path(d) / "bom.csv"
        bom.write_text(TS.BOM)
        dead = UK.Ctx(http=TS.Router(lambda m, u, b: (0, "blocked")), env={})
        rep = UK.run(bom, None, Path(d) / "s", Path(d) / "r", ctx=dead, now=NOW1)
        got = {s["check"]: (s["status"], s["reason"]) for s in rep["checks"]}
        assert set(got) == set(UK.CHECKS)
        assert all(v[0] == "skipped" for v in got.values()), got
        assert "MOUSER_API_KEY" in got["lifecycle"][1]
        assert "manifest" in got["upstream"][1] and "plan.json" in got["a365"][1] and "plan.json" in got["changes"][1]
        assert rep["exit_code"] == 0 and rep["new_changes"] == 0
        md = (Path(d) / "r.md").read_text()
        assert md.count("| skipped: ") == 4, md
        assert not (Path(d) / "s" / "lifecycle_state.json").exists()
        # with a plan but no workspace / token, the a365 check says which is missing
        plan = Path(d) / "plan.json"
        plan.write_text(json.dumps(TU.plan_items()))
        rep = UK.run(plan, ["a365"], Path(d) / "s", Path(d) / "r", ctx=dead, now=NOW1)
        assert "workspace" in section(rep, "a365")["reason"]
        rep = UK.run(plan, ["a365"], Path(d) / "s", Path(d) / "r", workspace="https://ws", ctx=dead, now=NOW1)
        assert section(rep, "a365")["status"] == "skipped" and "NEXAR_TOKEN" in section(rep, "a365")["reason"]
        rep = UK.run(plan, ["a365"], Path(d) / "s", Path(d) / "r", rules={"altium365": {"workspace": "https://ws"}},
                     ctx=dead, now=NOW1)
        assert "NEXAR_TOKEN" in section(rep, "a365")["reason"]                 # workspace taken from the rules
        # a credentialed source that never answers is an error (exit 2), not a skip
        rep = UK.run(bom, ["lifecycle"], Path(d) / "s", Path(d) / "r", ctx=UK.Ctx(http=dead.http, env=CREDS), now=NOW1)
        assert section(rep, "lifecycle")["status"] == "error" and rep["exit_code"] == 2


def _plan_in(d):
    TU.convert(d)                                                     # d/out/manifest.json from the KiCad fixtures
    plan = Path(d) / "out" / "plan.json"
    plan.write_text(json.dumps(TU.plan_items()))
    return plan


def test_upstream_new_only_then_apply_reconverts():
    with tempfile.TemporaryDirectory() as d:
        plan, st, out = _plan_in(d), Path(d) / "state", Path(d) / "r"
        http = TU.seeded_http(d)
        ctx = lambda files: UK.Ctx(http=http, gitlab=TU.U.GitLab(session=TU.FakeGitLab(files)), env={})
        go = lambda files, now, apply=False: UK.run(plan, ["upstream"], st, out, apply=apply, ctx=ctx(files), now=now)
        assert go(TU.upstream_now(), NOW1)["exit_code"] == 0              # manifest found next to the plan
        r = go(TU.upstream_now(TU.USB2, TU.REG), NOW2)
        assert kinds(r, "upstream") == [("KiCad changed", "footprint:USB_C_16P")], kinds(r, "upstream")
        assert "B12" in section(r, "upstream")["changes"][0]["detail"] and not r["applied_paths"]
        assert go(TU.upstream_now(TU.USB2, TU.REG), NOW3)["new_changes"] == 0   # reported once, not every week
        r = go(TU.upstream_now(TU.USB2, TU.REG, step=None), NOW3)          # the STEP model is deleted upstream too
        assert kinds(r, "upstream") == [("KiCad deleted", "footprint:USB_C_16P")], kinds(r, "upstream")

        old_sha = json.loads((plan.parent / "manifest.json").read_text())["entries"]["footprint:USB_C_16P"]["output_sha256"]
        r = go(TU.upstream_now(TU.USB2, TU.REG), NOW3, apply=True)
        # change control (#105): upkeep never applies an electrical change to a released part (pad B12 removed): it
        # is held, reported once, and only the ledger (with the proposal) is written
        assert kinds(r, "upstream") == [("held for approval", "footprint:USB_C_16P")], kinds(r, "upstream")
        assert "pad B12 removed" in section(r, "upstream")["changes"][0]["detail"]
        assert sorted(Path(p).name for p in r["applied_paths"]) == [".ecadlib", "library.ledger.jsonl"], r["applied_paths"]
        assert json.loads((plan.parent / "manifest.json").read_text())["entries"]["footprint:USB_C_16P"]["output_sha256"] == old_sha
        assert go(TU.upstream_now(TU.USB2, TU.REG), NOW3, apply=True)["new_changes"] == 0    # not again next week
        from ecadlib import change_cli as CC, ledger as LG
        [prop] = LG.Ledger(plan.parent).proposals()
        plan_text = plan.read_text()
        assert CC.approve(plan, [prop["part"]], who="Ann <ann@example.com>")[0]["result"] == "released"
        assert json.loads(plan.read_text()) == json.loads(plan_text)     # a kicad_import part is not a plan item
        new = json.loads((plan.parent / "manifest.json").read_text())["entries"]["footprint:USB_C_16P"]
        assert new["output_sha256"] != old_sha and new["sources"][0]["blob_id"] == TU.U.digests(TU.USB2)[1]
        assert "## Applied" in out.with_suffix(".md").read_text()
        r = go(TU.upstream_now(TU.USB2, TU.REG), NOW3)                    # library now matches upstream
        assert r["new_changes"] == 0 and r["exit_code"] == 0, kinds(r, "upstream")

        r = go(TU.upstream_now(TU.USB2, TU.REG, step=None), NOW3, apply=True)   # deleted: never applied
        s = section(r, "upstream")
        assert kinds(r, "upstream") == [("KiCad deleted", "footprint:USB_C_16P")] and not r["applied_paths"]
        assert any("needs a person" in n for n in s["notes"]), s["notes"]
        bad = UK.Ctx(http=http, gitlab=TU.U.GitLab(session=TU.FakeGitLab({}, fail=True)), env={})
        r = UK.run(plan, ["upstream"], st, out, ctx=bad, now=NOW3)
        assert section(r, "upstream")["status"] == "error" and r["exit_code"] == 2


def test_a365_drift_new_only():
    with tempfile.TemporaryDirectory() as d:
        items = TU.plan_items()
        plan = Path(d) / "plan.json"
        plan.write_text(json.dumps(items))
        ch, drift = TU.ws_nodes(items)
        st, out = Path(d) / "s", Path(d) / "r"
        go = lambda nodes, now: UK.run(plan, ["a365"], st, out, workspace="https://ws",
                                       ctx=UK.Ctx(design=TU.FakeWorkspace(nodes), env={}), now=now)
        r1 = go([ch, drift], NOW1)
        k = kinds(r1, "a365")
        assert ("A365 missing", "TPS62133RGTR") in k and ("A365 parameter", "AMS1117-3.3") in k and ("A365 symbol", "AMS1117-3.3") in k
        assert not [x for x in k if x[1] == "CH340C"] and r1["exit_code"] == 1
        assert go([ch, drift], NOW2)["new_changes"] == 0
        ch2 = TU.node("CH340C", "Components/ICs", {p["name"]: p["value"] for p in ch["details"]["parameters"]}, rev="r2",
                      comment=ch["comment"], description=ch["description"])
        r3 = go([ch2, drift], NOW3)
        assert kinds(r3, "a365") == [("A365 revision", "CH340C")], kinds(r3, "a365")
        assert section(r3, "a365")["changes"][0]["was"] == "r1"


# ------------------------------------------------------------------ publishing (GitHub / GitLab, [notify]): removed 2026-12-15
class NoNet:
    """Every way out of the process shut: urllib, requests and the upkeep context's own HTTP. Records what was tried."""
    def __init__(self):
        self.tried = []

    def __enter__(self):
        from unittest import mock
        import requests, urllib.request

        def stop(*a, **k):
            self.tried.append(repr(a[:2])[:200])
            raise OSError("no network in this test")
        self._p = [mock.patch.object(urllib.request, "urlopen", stop), mock.patch.object(requests.Session, "request", stop)]
        for p in self._p:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self._p:
            p.stop()


def _bom(d):
    bom = Path(d) / "bom.csv"
    bom.write_text(TS.BOM)
    return bom


def test_cli_exit_codes_and_state():
    with tempfile.TemporaryDirectory() as d:
        bom = _bom(d)
        w, st = World(), Path(d) / "s"
        args = [str(bom), "--checks", "lifecycle,sourcing", "--state", str(st), "-o", str(Path(d) / "r")]
        assert UK.main(args + ["--no-save"], ctx=w.ctx()) == 1                # new changes; a dry run saves nothing
        assert not (st / "lifecycle_state.json").exists()
        assert UK.main(args, ctx=w.ctx()) == 1 and (st / "lifecycle_state.json").exists()
        assert "## Price and stock" not in (Path(d) / "r.md").read_text()
        assert UK.main(args, ctx=w.ctx()) == 0                                # reported once
        assert UK.main(args + ["--no-notify"], ctx=w.ctx()) == 0              # still accepted: nothing is posted anyway
        assert UK.main(args + ["--no-save"], ctx=w.ctx()) == 0
        assert UK.main([str(bom), "--checks", "bogus", "--state", str(st), "-o", str(Path(d) / "r")]) == 2
        assert UK.main([str(Path(d) / "missing.csv"), "-o", str(Path(d) / "r")]) == 2
        assert cli.COMMANDS["upkeep"][0] == "ecadlib.upkeep"


def test_removed_publishing_options_are_refused_with_a_message():
    import io
    from contextlib import redirect_stderr, redirect_stdout
    from unittest import mock
    with tempfile.TemporaryDirectory() as d:
        bom, st, out = _bom(d), Path(d) / "s", Path(d) / "r"
        args = [str(bom), "--checks", "lifecycle", "--state", str(st), "-o", str(out)]
        w = World()
        with NoNet() as net:
            for extra in (["--github", "issue"], ["--github", "pr", "--apply"], ["--gitlab", "issue"],
                          ["--gitlab", "pr", "--gitlab-project", "acme/lib"], ["--repo", "me/lib"], ["--base", "main"],
                          ["--gitlab-api", "https://gitlab.example.com/api/v4"], ["--no-notify", "--github", "issue"]):
                with redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()):
                    assert UK.main(args + extra, ctx=w.ctx()) == 2, extra
                msg = err.getvalue()
                flag = next(x for x in extra if x != "--no-notify" and x.startswith("--"))
                assert "removed on 2026-12-15" in msg and flag in msg and "unrecognized" not in msg, msg
                assert msg.count("\n") == 1 and "Nothing was checked or saved" in msg, msg
            # the same through `ecadlib upkeep`
            with redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()):
                assert cli.main(["upkeep"] + args + ["--github", "issue"]) == 2
            assert "removed on 2026-12-15" in err.getvalue(), err.getvalue()
        assert not net.tried and not st.exists() and not out.with_suffix(".md").exists()   # refused before any check
        # the environment that used to fill --repo / --gitlab-project / --gitlab-api (Actions, GitLab CI) changes nothing
        env = {"GITHUB_REPOSITORY": "me/lib", "CI_PROJECT_PATH": "g/lib", "CI_API_V4_URL": "https://gitlab.example.com/api/v4",
               "GITHUB_TOKEN": "ghs_x", "GITLAB_TOKEN": "glpat-x", "SLACK_WEBHOOK_URL": "https://hooks.slack.com/services/T/B/x"}
        with mock.patch.dict(os.environ, env), NoNet() as net, redirect_stdout(io.StringIO()):
            assert UK.main(args, ctx=w.ctx()) == 1 and (st / "lifecycle_state.json").exists()
        assert not net.tried, net.tried
        with redirect_stdout(io.StringIO()) as h:                             # the help no longer offers them
            try:
                UK.main(["-h"])
            except SystemExit:
                pass
        assert "--apply" in h.getvalue() and not any(f in h.getvalue() for f in UK.REMOVED_FLAGS + ("--no-notify",)), h.getvalue()
        from ecadlib import completion
        offered = completion.tree()["upkeep"]["options"]                  # nor does shell completion
        assert "--apply" in offered and not any(f in offered for f in UK.REMOVED_FLAGS + ("--no-notify",)), offered


OLD_PUBLISHING = '''[upkeep]
checks = ["lifecycle"]

[agent]
github_repo = "me/lib"
github_token_env = "GITHUB_TOKEN"
github_api = "https://api.github.com"
git_host = "gitlab"
gitlab_project = "group/lib"
gitlab_token_env = "GITLAB_TOKEN"
gitlab_api = "https://gitlab.example.com/api/v4"

[agent.proof]
max_pages = 4

[notify]
retries = 5
timeout_s = 20
backoff_s = 1.0

[[notify.targets]]
name = "chan"
type = "slack"
url_env = "SLACK_WEBHOOK_URL"
events = ["upkeep_changes"]
'''
SAME_WITHOUT = '''[upkeep]
checks = ["lifecycle"]

[agent.proof]
max_pages = 4
'''


def test_old_settings_with_notify_or_git_host_keys_still_load_with_a_note():
    import io
    from contextlib import redirect_stderr, redirect_stdout
    from unittest import mock
    from ecadlib import doctor as DR, rules as RU
    with tempfile.TemporaryDirectory() as d:
        old, same = Path(d) / "old" / "ecadlib.toml", Path(d) / "same" / "ecadlib.toml"
        for f, t in ((old, OLD_PUBLISHING), (same, SAME_WITHOUT)):
            f.parent.mkdir()
            f.write_text(t)
        with redirect_stderr(io.StringIO()) as err:
            r = RU.load(old)
            again = RU.load(old)                                              # the note once per file, not per load
        lines = err.getvalue().splitlines()
        assert len(lines) == 1, lines
        assert lines[0].startswith(f"note: {old}: [notify], agent.git_host") and "removed on 2026-12-15" in lines[0], lines
        assert all(f"agent.{k}" in lines[0] for s, k in RU.PUBLISHING_KEYS), lines
        with redirect_stderr(io.StringIO()) as err2:
            b = RU.load(same)
        assert err2.getvalue() == ""                                          # a file without them: no note
        # nothing else changes: the same rules as the file without those lines
        plain = lambda x: {k: v for k, v in x.items() if k != "_file"}
        assert plain(r) == plain(b) == plain(again), (r["_set"], b["_set"])
        assert "notify" not in r and r["agent"] == b["agent"] and r["agent"]["proof"]["max_pages"] == 4
        assert r["upkeep"]["checks"] == ["lifecycle"]
        # values the old checks refused are ignored too, never a crash; JSON files as well
        bad = Path(d) / "bad" / "ecadlib_rules.json"
        bad.parent.mkdir()
        bad.write_text(json.dumps({"notify": {"targets": "garbage", "backoff_s": 999}, "agent": {"git_host": "svn",
                                   "gitlab_api": "http://x", "github_repo": "not a repo"}}))
        with redirect_stderr(io.StringIO()):
            assert "notify" not in RU.load(bad) and set(RU.load(bad)["agent"]) == {"proof"}
            assert "notify" not in RU.load({"notify": {"targets": []}})        # a dict, as tools pass it
            with redirect_stdout(io.StringIO()) as shown:
                assert RU.main(["check", str(old)]) == 0
        assert '"notify"' not in shown.getvalue() and "gitlab" not in shown.getvalue()
        assert "notify" not in RU.DEFAULTS and set(RU.DEFAULTS["agent"]) == {"proof"}
        # the doctor reads it without a GitHub key line or a git warning
        checks = {c["check"]: c for c in DR.check_keys(r, {}) + DR.check_packages(which=lambda t: None, rules=r)}
        assert "key github" not in checks and checks["tool git"]["level"] == "OK", checks
        # an upkeep run with it reports as before and posts nothing (the old code posted to the Slack target here)
        bom = _bom(d)
        args = [str(bom), "--rules", str(old), "--state", str(Path(d) / "s"), "-o", str(Path(d) / "r")]
        with mock.patch.dict(os.environ, {"SLACK_WEBHOOK_URL": "https://hooks.slack.com/services/T/B/x"}), NoNet() as net, \
                redirect_stdout(io.StringIO()) as printed, redirect_stderr(io.StringIO()):
            assert UK.main(args, ctx=World().ctx()) == 1
        assert not net.tried and "notify:" not in printed.getvalue(), (net.tried, printed.getvalue())
        rep = json.loads((Path(d) / "r.json").read_text())
        assert [s["check"] for s in rep["checks"]] == ["lifecycle"] and rep["new_changes"] > 0
        assert not {"github", "gitlab", "notify"} & set(rep)


def test_rules_defaults_and_checks():
    assert UK.upkeep_rules(None) == UK.DEFAULTS and UK.upkeep_rules({})["checks"] == list(UK.CHECKS)
    assert UK.upkeep_rules({"upkeep": {"checks": ["a365"], "schedule": "daily"}})["schedule"] == "daily"
    assert isinstance(UK.load_rules(None, start=tempfile.gettempdir()), dict)
    with tempfile.TemporaryDirectory() as d:
        bom = Path(d) / "bom.csv"
        bom.write_text(TS.BOM)
        rep = UK.run(bom, None, Path(d) / "s", Path(d) / "r", rules={"upkeep": {"checks": ["a365"], "schedule": "daily"}},
                     ctx=World().ctx(), now=NOW1)
        assert [s["check"] for s in rep["checks"]] == ["a365"] and rep["schedule"] == "daily"
        assert "(daily)" in (Path(d) / "r.md").read_text()


def test_workspace_and_mcp_tool():
    assert "upkeep_run" in {t["name"] for t in M.TOOLS}
    with tempfile.TemporaryDirectory() as d:
        ws = Workspace(Path(d) / "ws", offline=True)
        (ws.root / "uploads" / "bom.csv").write_text(TS.BOM)        # flat upload: upkeep/bom
        bom = "uploads/bom.csv"
        r = M.call_tool(ws, "upkeep_run", {"bom": bom, "checks": ["upstream", "a365"]})
        assert [c["status"] for c in r["checks"]] == ["skipped", "skipped"] and r["exit_code"] == 0, r
        assert r["reports"] == ["upkeep/bom/upkeep.md", "upkeep/bom/upkeep.json"] and r["input"] == "uploads/bom.csv"
        assert (ws.root / "upkeep" / "bom" / "upkeep.md").exists()


def test_example_workflow_is_an_example_only():
    root = Path(__file__).resolve().parents[1]
    y = (root / "examples" / "upkeep.yml").read_text()
    for s in ("cron:", "workflow_dispatch", "NEXAR_CLIENT_ID", "NEXAR_CLIENT_SECRET", "DIGIKEY_CLIENT_ID",
              "DIGIKEY_CLIENT_SECRET", "MOUSER_API_KEY", "NEXAR_TOKEN", "contents: read", "GITHUB_STEP_SUMMARY",
              "upload-artifact", "python -m ecadlib upkeep", "out/upkeep_state"):
        assert s in y, s
    for s in ("--github", "--gitlab", "issues: write", "pull-requests", "contents: write", "GITHUB_TOKEN"):   # removed 2026-12-15
        assert s not in y, s
    assert not any("ecadlib upkeep" in f.read_text() for f in (root / ".github" / "workflows").glob("*.yml"))
    try:
        import yaml
    except ImportError:
        skip("PyYAML not installed (the text checks before this ran)")
    doc = yaml.safe_load(y)
    assert doc[True]["schedule"][0]["cron"] and "workflow_dispatch" in doc[True]            # `on:` parses as True


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
