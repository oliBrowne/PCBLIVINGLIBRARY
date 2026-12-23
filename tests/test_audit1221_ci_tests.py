"""The test runner and the workflows (code audit of 2026-12-21, T8 to T10, T14, T16, SEC-16): the suite runs in several
processes with the same result as in one, a failing, crashing or hanging file is red either way, a test that cannot run
says so, no test waits out a real minute, reaches the internet or leaves a workspace in the checkout.
Run:  python3 -m tests.run_all test_audit1221_ci_tests"""
import ast, os, re, shutil, subprocess, sys, time
from pathlib import Path

from tests.fixtures_lite import lite, skip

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


# ---------------------------------------------------------------- T9: a test that cannot run says so
def test_no_test_ends_early_without_a_word():
    """A plain `return` out of a test (no LibreOffice, not on Windows, ...) is counted as a test that passed: about 60
    did that. It says fixtures_lite.skip(why). The few left end where they have checked what they are for."""
    fine = {("test_fuzz1030_state", "test_altium_file_cut_inside_its_header_is_a_clean_error"),            # the error it wants
            ("test_review1029_injection", "test_crosscheck_infinity_in_a_second_read_is_not_agreement")}   # refused: as good
    silent = []
    for p in sorted((ROOT / "tests").glob("test_*.py")):
        for f in ast.parse(p.read_text(encoding="utf-8")).body:
            if isinstance(f, ast.FunctionDef) and f.name.startswith("test_") and (p.stem, f.name) not in fine:
                silent += [f"{p.stem}.{f.name}, line {r.lineno}" for r in _early(f.body[:-1])]
    assert not silent, silent


def test_a_test_that_asks_for_a_folder_or_a_monkeypatch_says_so():
    """pytest hands tmp_path and monkeypatch to whoever names them; run_all, which the CI runs, calls a test without @lite with
    nothing. One lost its @lite when two branches were joined: green here with pytest, red on GitHub (2026-12-23)."""
    bare = [f"{p.stem}.{f.name}, line {f.lineno}" for p in sorted((ROOT / "tests").glob("test_*.py")) for f in ast.parse(p.read_text(encoding="utf-8")).body
            if isinstance(f, ast.FunctionDef) and f.name.startswith("test_") and not f.decorator_list and len(f.args.args) > len(f.args.defaults)]
    assert not bare, bare


def _early(body):
    """The `return` statements of these blocks, not of a function or class in them, whose own block asserts nothing."""
    out = []
    for s in body:
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for part in [getattr(s, k, None) or [] for k in ("body", "orelse", "finalbody")] + [h.body for h in getattr(s, "handlers", [])]:
            checks = any(isinstance(x, (ast.Assert, ast.Raise)) for b in part for x in ast.walk(b))
            out += [b for b in part if isinstance(b, ast.Return) and not checks and not _is_skip(b.value)] + _early(part)
    return out


def _is_skip(value):
    """return KR._skip("kicad-cli"): the helper raises."""
    f = getattr(value, "func", None)
    return getattr(f, "attr", getattr(f, "id", "")) in ("skip", "_skip")


# ---------------------------------------------------------------- T16: no test reaches the internet
@lite
def test_no_host_but_this_computer_is_reached_here_or_in_a_child(tmp_path):
    """Names are not looked up and addresses not connected to; this computer answers as always. In the run itself and in
    a Python it starts, also one whose PYTHONPATH the test set (it keeps the guard's folder)."""
    code = ("import errno, socket, sys\n"
            "srv = socket.create_server(('127.0.0.1', 0)); port = srv.getsockname()[1]\n"
            "for h in ('localhost', '127.0.0.1'): socket.create_connection((h, port), 5).close()\n"
            "assert socket.getaddrinfo('10.0.0.5', 80)[0][4][0] == '10.0.0.5'\n"
            "assert socket.getfqdn('127.0.0.1') == '127.0.0.1'\n"
            "for go in (lambda: socket.create_connection(('jlcpcb.com', 443), 5), lambda: socket.getaddrinfo('easyeda.com', 443)):\n"
            "    try: go(); sys.exit('a name was looked up')\n"
            "    except socket.gaierror as e: assert 'no test reaches the internet' in str(e), e\n"
            "s = socket.socket(); s.settimeout(5)\n"
            "try: s.connect(('192.0.2.1', 80)); sys.exit('connected')\n"
            "except OSError as e: assert e.errno == errno.ENETUNREACH and 'no test reaches' in str(e), e\n"
            "assert s.connect_ex(('192.0.2.1', 80)) == errno.ENETUNREACH\n")
    exec(code, {})
    for env in (None, dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT), os.environ["PYTHONPATH"]]))):
        r = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr[-1500:]
    assert not [k for k in os.environ if k.upper() in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")]     # (a proxy would be asked instead)
    lost = [f"{p.name}: {l.strip()}" for p in sorted((ROOT / "tests").glob("test_*.py")) for l in p.read_text(encoding="utf-8").splitlines()
            if re.search(r"""PYTHONPATH["']?\s*[=:]\s*str\((ROOT|REPO)\)""", l)]
    assert not lost, f"these children lose the guard: keep os.environ['PYTHONPATH'] behind the checkout: {lost}"


# ---------------------------------------------------------------- T14: no workspace left in the checkout
@lite
def test_no_test_leaves_a_workspace_where_the_run_was_started(tmp_path, monkeypatch):
    """`ecadlib init` without --workspace makes ./ecadlib_workspace, and ecadlib then prefers it in every later run there.
    The runner is red when one appears."""
    from tests import test_rules_infer as RI
    monkeypatch.chdir(tmp_path)
    RI.test_split_evidence_asks_one_question()
    RI.test_init_never_overwrites_without_confirmation()
    RI.test_init_prints_a_numeric_setting()
    assert os.listdir(tmp_path) == []
    d = tmp_path / "mini"
    d.mkdir()
    text = "import os\ndef test_x(): os.mkdir('ecadlib_workspace')\n"
    for args in ((), ("-j", "2")):
        rc, lines = suite(d, {**GOOD, "test_b": text}, *args)
        assert rc == 1 and lines[-2:] == ["failed:", "  ecadlib_workspace"], lines
        (d / "ecadlib_workspace").rmdir()


# ---------------------------------------------------------------- the workflows, read as text (CI has no YAML parser)
def jobs(name):
    """{job: its text} of a workflow file, without the comments."""
    text = re.sub(r"(?m)(^|\s)#.*$", "", (FLOWS / name).read_text(encoding="utf-8"))
    parts = re.split(r"(?m)^  ([\w-]+):\s*$", text.split("\njobs:\n")[1])
    return dict(zip(parts[1::2], parts[2::2]))


def steps(job):
    return re.split(r"(?m)^      - ", job.split("    steps:\n")[1])[1:]


def test_no_ci_job_runs_for_hours_or_for_a_push_that_was_replaced():
    """A job without timeout-minutes runs for six hours when it hangs. A pull request's newer push stops its older run;
    a run on main or of a release has a group of its own, so nothing stops it."""
    for f in sorted(FLOWS.glob("*.yml")):
        for name, job in jobs(f.name).items():
            assert re.search(r"(?m)^    (timeout-minutes: \d+|uses: \./\S+)$", job), (f.name, name)
        head = f.read_text(encoding="utf-8").split("\njobs:\n")[0]
        if re.search(r"(?m)^  pull_request:", head):
            group = f"{f.stem}-${{{{ github.event.pull_request.number || github.run_id }}}}"
            assert f"\nconcurrency:\n  group: {group}\n  cancel-in-progress: true\n" in head, f.name


def test_every_suite_run_on_ci_uses_all_cores_and_limits_its_skips():
    runs = [(f.name, line.strip()) for f in sorted(FLOWS.glob("*.yml")) for job in jobs(f.name).values()
            for line in job.splitlines() if "tests.run_all" in line]
    assert sorted(f for f, _ in runs) == ["macos.yml", "release.yml", "tests.yml", "tests.yml", "windows.yml"], runs
    for f, line in runs:
        assert "--max-skips " in line and ("-j auto" in line or "test_kicad_real" in line), (f, line)


def test_the_page_tests_and_the_kicad_tests_can_stop_a_pull_request():
    """The three browser tests ran on no machine, and a file KiCad cannot open was only a note beside a green run."""
    t = jobs("tests.yml")
    assert "ECADLIB_CHROMIUM: ${{ matrix.python == '3.13' && '/usr/bin/google-chrome' || '' }}" in t["test"]
    assert "'3.13'" not in t["test"].replace("matrix.python == '3.13'", "") and '"3.13"]' in t["test"]
    mild = re.search(r"continue-on-error: \$\{\{ (.*) \}\}", t["kicad"])[1]
    assert mild == "matrix.kicad == 'ubuntu' || contains(matrix.kicad, 'kicad-8.0')"
    assert "ppa:kicad/kicad-9.0-releases" in t["kicad"] and "ppa:kicad/kicad-10.0-releases" in t["kicad"]
    assert [name for name, job in t.items() if "continue-on-error" in job] == ["kicad"]
    assert '        python: ["3.13"]\n' in t["accuracy-gate"]      # the suite runs the gate on every Python and system


@lite
def test_a_kicad_job_does_not_pass_on_another_kicad(tmp_path):
    """apt-get update says nothing when only KiCad's package list fails, and apt then installs Ubuntu's KiCad 7."""
    if os.name == "nt" or not shutil.which("bash"):
        skip("no bash here")
    step = next(s for s in steps(jobs("tests.yml")["kicad"]) if "Install KiCad" in s).split("run: |\n")[1]
    step = step.replace('/usr/bin/python3 -c "import pcbnew; print(pcbnew.Version())"', "echo done")
    for name, body in {"sudo": 'case "$*" in *install*) echo x >> tries;; esac', "sleep": "",
                       "kicad-cli": '[ $(wc -l < tries) -ge $GOOD ] && echo 10.0.8 || echo 7.0.11'}.items():
        (tmp_path / name).write_text(f"#!/bin/bash\n{body}\n")
        (tmp_path / name).chmod(0o755)

    def run(kicad, good):
        (tmp_path / "tries").write_text("")
        r = subprocess.run(["bash", "-e", "-c", step.replace("${{ matrix.kicad }}", kicad)], cwd=tmp_path, capture_output=True,
                           text=True, env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "GOOD": str(good)})
        return r.returncode, len((tmp_path / "tries").read_text().split())
    assert run("ppa:kicad/kicad-10.0-releases", 1) == (0, 1)
    assert run("ppa:kicad/kicad-10.0-releases", 2) == (0, 2)
    assert run("ppa:kicad/kicad-10.0-releases", 9) == (1, 4)
    assert run("ubuntu", 9) == (0, 1)


def test_only_a_release_is_signed():
    """SEC-16: with the signing account set, every branch and pull request came out as a signed installer."""
    job = jobs("windows.yml")["installer"]
    assert "      SIGN: ${{ vars.AZURE_SIGNING_ACCOUNT != '' && startsWith(github.ref, 'refs/tags/v') }}\n" in job
    signing = [s for s in steps(job) if re.search(r"signing-action|secrets\.|AuthenticodeSignature", s)]
    assert len(signing) == 3 and all("\n        if: env.SIGN == 'true'\n" in s for s in signing)
    # a called workflow gets no secret by itself: the release hands on every one that signing needs
    asked, given = set(re.findall(r"secrets\.(\w+)", job)), jobs("release.yml")["windows"]
    called = (FLOWS / "windows.yml").read_text(encoding="utf-8").split("\njobs:\n")[0].split("  workflow_call:\n")[1]
    assert len(asked) == 3
    for name in asked:
        assert f"      {name}: ${{{{ secrets.{name} }}}}\n" in given and f"\n      {name}:\n" in called, name


def test_a_release_waits_for_windows_and_has_an_installer_under_a_lasting_name():
    """PyPI took the version while the Windows suite could still fail; and no download link outlived a release."""
    r = jobs("release.yml")
    assert "    needs: [build, windows]" in r["pypi"] and "    needs: [build, windows]" in r["github-release"]
    copy = [i for i, s in enumerate(steps(r["github-release"])) if "cp dist/ecadlib-setup-*.exe dist/ecadlib-setup.exe" in s]
    make = [i for i, s in enumerate(steps(r["github-release"])) if "gh release create" in s and "gh release upload" in s]
    assert len(copy) == len(make) == 1 and copy < make
