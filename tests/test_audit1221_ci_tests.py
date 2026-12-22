"""The test runner and the workflows (code audit of 2026-12-21, T8 to T10, T14, T16, SEC-16): the suite runs in several
processes with the same result as in one, a failing, crashing or hanging file is red either way, a test that cannot run
says so, no test waits out a real minute, reaches the internet or leaves a workspace in the checkout.
Run:  python3 -m tests.run_all test_audit1221_ci_tests"""
import os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

from tests.fixtures_lite import lite

ROOT = Path(__file__).resolve().parent.parent
FLOWS = ROOT / ".github" / "workflows"


# ---------------------------------------------------------------- T10: no test sleeps for real
@lite
def test_no_test_waits_out_the_batch_poll_or_the_retry_pause(monkeypatch):
    """60 s and 31 s of every suite run were time.sleep: the fake batch was "in progress" once, and one reader was made
    without the stand-in for sleep that its neighbour has."""
    from tests import test_bughunt_dsb as DSB, test_eval as EV
    asked = []
    monkeypatch.setattr(time, "sleep", asked.append)
    EV.test_a_batch_run_records_half_price_and_replays_it()
    DSB.test_ds37_unknown_size_url_pdf_is_not_priced_on_a_silent_30_page_guess()
    assert sum(asked) < 1, asked


# ---------------------------------------------------------------- T10: the runner, on a small suite of its own
GOOD = {"test_a": "import unittest\n"
                  "def test_one(): print('said by one')\n"
                  "def test_two(): pass\n"
                  "def test_cannot(): raise unittest.SkipTest('no such tool')\n",
        "test_b": "def test_right(): pass\n",
        "test_c": "def test_last(): pass\n"}


def suite(d, files, *args, env=None):
    """Run tests/run_all.py on these files alone -> (exit code, its lines). The folder has nothing else of ours."""
    t = Path(d) / "tests"
    shutil.rmtree(t, ignore_errors=True)
    t.mkdir()
    (t / "__init__.py").write_text("")
    shutil.copy(ROOT / "tests" / "run_all.py", t)
    for name, text in files.items():
        (t / f"{name}.py").write_text(text)
    e = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "GITHUB_ACTIONS")}
    r = subprocess.run([sys.executable, "-m", "tests.run_all", *args], cwd=d, env={**e, **(env or {})}, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=120)
    return r.returncode, (r.stdout + r.stderr).splitlines()


def results(lines):
    return [l for l in lines if l.startswith(("ok ", "FAIL ", "skip "))]


@lite
def test_the_split_run_is_the_same_run(tmp_path):
    """Same tests, same order, same output, same counts, same exit code, whatever the number of processes: 30 files, so
    that -j makes three groups."""
    many = {**GOOD, **{f"test_n{i:02d}": f"def test_x(): print('from {i}')\ndef test_y(): pass\n" for i in range(27)}}
    took = re.compile(r" in [\d.]+s$")
    one, three = (suite(tmp_path, many, *a) for a in ((), ("-j", "3")))
    assert one[0] == three[0] == 0
    assert [took.sub("", l) for l in one[1]] == [took.sub("", l) for l in three[1]]
    assert len(results(one[1])) == 5 + 2 * 27 and any(l.startswith("58/59 passed, 1 skipped") for l in one[1]), one[1][-4:]
    names = [suite(tmp_path, many, "--list", *a)[1] for a in ((), ("-j", "auto"))]
    assert names[0] == names[1] and names[0][-1] == "59 tests" and "test_n26.test_y" in names[0], names


@lite
def test_a_failing_a_crashing_and_a_hanging_file_are_red_and_hide_nothing(tmp_path):
    """Each wrong file: a red run that names the test, in one process and in several. In several the files after it still
    run, also when the process ends with exit code 0 (os._exit in a test ended the old run green)."""
    wrong = {"fails": ("def test_before(): pass\ndef test_bad(): assert 1 == 2, 'one is not two'\n", "one is not two"),
             "exits": ("def test_before(): pass\ndef test_bad(): raise SystemExit(0)\n", "SystemExit"),
             "crashes": ("import os\ndef test_before(): pass\ndef test_bad(): os.abort()\n", "ended or hung"),
             "vanishes": ("import os\ndef test_before(): pass\ndef test_bad(): os._exit(0)\n", "ended or hung"),
             "hangs": ("import time\ndef test_before(): pass\ndef test_bad(): time.sleep(90)\n", "line 3 in test_bad"),
             "no import": ("import nothing_of_that_name\ndef test_bad(): pass\n", "nothing_of_that_name")}
    for how, (text, said) in wrong.items():
        rc, lines = suite(tmp_path, {**GOOD, "test_b": text}, "-j", "2", "--limit", "3")
        bad = "test_b" if how == "no import" else "test_b.test_bad"
        assert rc == 1 and f"FAIL  {bad}" in lines and any(said in l for l in lines), (how, rc, lines)
        assert "ok    test_c.test_last" in lines and lines[-2:] == ["failed:", f"  {bad}"], (how, lines)
        assert how == "no import" or "ok    test_b.test_before" in lines, (how, lines)
        if how != "vanishes":                       # (one process cannot tell that from its own end)
            rc, lines = suite(tmp_path, {**GOOD, "test_b": text}, "--limit", "3")
            assert rc not in (0, None) and any(said in l for l in lines) or how == "crashes" and rc, (how, rc, lines)


@lite
def test_a_thread_left_hanging_at_the_end_is_red(tmp_path):
    """A thread a test left running keeps the process from ending: seen as well, not waited for until the job is stopped."""
    text = "import threading, time\ndef test_x(): threading.Thread(target=time.sleep, args=(90,)).start()\n"
    rc, lines = suite(tmp_path, {**GOOD, "test_b": text}, "-j", "2", "--limit", "3")
    assert rc == 1 and "ok    test_b.test_x" in lines and any("did not end as it should" in l for l in lines), lines
