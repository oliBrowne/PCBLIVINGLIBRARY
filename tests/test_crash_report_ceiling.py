"""The crash-report endpoint (api/crash-report.js) when its ceiling on new issues is reached, when its store fails,
and when one address is written in different ways (review 2026-11-23, 2.5: what was still open after #295).
The checks are in tests/crash_report_ceiling_check.js. Needs node (skipped without it).
Run:  python3 -m tests.run_all test_crash_report_ceiling"""
import re, shutil, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_past_the_ceiling_nothing_is_posted_and_a_store_failure_leaves_nothing_behind():
    node = shutil.which("node")
    if not node:
        print("      (node not installed: skipped)")
        return
    r = subprocess.run([node, str(ROOT / "tests" / "crash_report_ceiling_check.js")], capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_privacy_texts_state_the_limits_the_endpoint_has_and_no_overflow_issue():
    """The numbers in PRIVACY.md and site/privacy.html are the ones in LIMITS (read from the code: no node needed)."""
    js = (ROOT / "api" / "crash-report.js").read_text(encoding="utf-8")
    lim = {k: int(n) for k, n in re.findall(r"^\s+(\w+): \[(\d+), \d+\],", js, re.M)}
    for k in ("newIssues", "newIssuesDay", "newPerIp", "newPerIpDay"):
        assert k in lim, f"LIMITS.{k} was not found in api/crash-report.js: {lim}"
    want = (f"at most {lim['newIssues']} new issues an hour and {lim['newIssuesDay']} a day, and at most "
            f"{lim['newPerIp']} an hour and {lim['newPerIpDay']} a day that one address caused")
    for name in ("PRIVACY.md", "site/privacy.html"):
        text = " ".join((ROOT / name).read_text(encoding="utf-8").split())
        assert want in text, f"{name} must say: {want}"
        assert "refused and not filed" in text, name
        assert "a crash's id" in text and "nothing else from the report" in text, f"{name}: what the store holds"
    assert "overflow" not in js, "past the ceiling the endpoint posts nothing"
