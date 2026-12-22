"""Run every tests/test_*.py module (plain functions, no pytest needed). Exit 1 if any test fails.
    python3 -m tests.run_all [-j N] [--max-skips N] [--limit S] [--list] [name-filter ...]
-j N runs the files in N processes at a time (-j auto: one per core), always the same GROUP files to a process: the same
tests, the same output in the same order, the same exit code. A test that cannot run on this machine raises
unittest.SkipTest with the reason (fixtures_lite.skip): it is printed as `skip`, counted, and listed at the end.
--max-skips N: fail when more than N are skipped. --limit S: a test that takes longer than S seconds hangs; every
thread's stack is printed and the run is red. --list: print the names of the tests, run nothing."""
import argparse, faulthandler, importlib, json, os, subprocess, sys, tempfile, time, traceback, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
GROUP = 12              # files to a process with -j: about 50 processes, 1 to 2 s each to start
FIRST = {"test_e2e", "test_ui_browser", "test_integration_flows", "test_review1123_round3_std_parts"}   # slow files:
                        # started first, so that the run does not end on one of them (only the time depends on this)


def failed(name, why):
    """What is printed for a failed test; on GitHub also an annotation, readable without the job log."""
    text = f"FAIL  {name}\n{why.rstrip()}\n"
    if os.environ.get("GITHUB_ACTIONS"):
        text += f"::error title=FAIL {name}::" + why[-3000:].replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A") + "\n"
    return text


def watch(limit):
    """From now on: after `limit` seconds print every thread's stack and end this process with exit code 1."""
    if limit:
        faulthandler.dump_traceback_later(limit, exit=True, file=sys.__stderr__)


def here(files, a, tell=lambda *row: None):
    """Run these files' tests in this process -> rows of (kind, name, why, seconds), kind "ok", "skip" or "FAIL".
    tell gets every row, and ("start", name) before each file and each test."""
    rows = []

    def run(name, fn):
        tell("start", name)
        watch(a.limit)
        t0, kind, why = time.time(), "ok", ""
        try:
            got = fn()
        except unittest.SkipTest as e:
            got, kind, why = None, "skip", " ".join(str(e).split()) or "no reason given"
        except (Exception, SystemExit):
            got, kind, why = None, "FAIL", traceback.format_exc()
        faulthandler.cancel_dump_traceback_later()
        return got, (kind, name, why, time.time() - t0)

    def done(row, text):
        rows.append(row)
        print(text.rstrip("\n"), flush=True)
        tell(*row)
    for stem in files:
        mod, row = run(stem, lambda: importlib.import_module(f"tests.{stem}"))
        if row[0] != "ok":
            done(row, failed(stem, row[2]) if row[0] == "FAIL" else f"skip  {stem}: {row[2]}")
            continue
        for n, fn in list(vars(mod).items()):
            name = f"{stem}.{n}"
            if not n.startswith("test_") or not callable(fn) or (a.filter and not any(s in name for s in a.filter)):
                continue
            if a.list:
                done(("ok", name, "", 0.0), name)
                continue
            row = run(name, fn)[1]
            done(row, failed(name, row[2]) if row[0] == "FAIL" else f"skip  {name}: {row[2]}" if row[0] == "skip" else f"ok    {name}")
    tell("end")
    return rows


def group(files, a):
    """Run these files in a process of their own -> (its output, its rows). When it dies or hangs, the test it was in
    has failed, and a new process runs the files after that one."""
    out, rows = b"", []
    env, own = dict(os.environ), Path(tempfile.gettempdir())
    if own.name.startswith("ecadlib-tests-"):       # this process's temp root (tests/__init__.py): the new one makes its
        env.update({k: str(own.parent) for k in ("TMPDIR", "TEMP", "TMP")})      # own beside it, not in it (long paths)
    while files and not a.stopped:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            log, told = Path(d) / "log", Path(d) / "told"
            told.touch()
            with open(log, "wb") as f:              # not a pipe: a program the tests left running would hold it open
                rc = subprocess.run([sys.executable, "-m", "tests.run_all", "--files", ",".join(files), "--tell", str(told),
                                     "--limit", str(a.limit), *(["--list"] if a.list else []), *a.filter],
                                    stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, env=env).returncode
            out += log.read_bytes()
            got = [json.loads(line) for line in told.read_text(encoding="utf-8").splitlines()]
        new = [tuple(r) for r in got if len(r) == 4]
        rows += new
        ended = bool(got) and got[-1] == ["end"]
        if ended and rc == int(any(r[0] == "FAIL" for r in new)):
            break
        name = files[-1] if ended else next((r[1] for r in reversed(got) if r[0] == "start"), files[0])
        why = f"the process {'did not end as it should after this file' if ended else 'ended or hung in this test'} (exit code {rc})"
        rows.append(("FAIL", name, why, 0.0))
        out += failed(name, why).encode()
        files = files[files.index(name.split(".")[0]) + 1:]
    return out, rows


def split(files, n, a):
    """Run the files in n processes at a time -> their rows. Output and rows come in the order of the files."""
    groups, rows = [files[i:i + GROUP] for i in range(0, len(files), GROUP)], []
    with ThreadPoolExecutor(n) as pool:
        runs = {i: pool.submit(group, groups[i], a) for i in sorted(range(len(groups)), key=lambda i: not FIRST & set(groups[i]))}
        try:
            for i in range(len(groups)):
                out, got = runs[i].result()
                rows += got
                sys.stdout.flush()
                if hasattr(sys.stdout, "buffer"):
                    sys.stdout.buffer.write(out)
                    sys.stdout.buffer.flush()
                else:                                # a test that took over stdout
                    sys.stdout.write(out.decode("utf-8", "replace"))
        except BaseException:                       # Ctrl-C: start nothing more
            a.stopped = True
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return rows


def report(rows, a, took):
    """Print the summary -> the exit code."""
    ok, skipped, bad = ([r for r in rows if r[0] == k] for k in ("ok", "skip", "FAIL"))
    if a.list:
        print(f"\n{len(ok)} tests")
    else:
        print(f"\n{len(ok)}/{len(rows)} passed{f', {len(skipped)} skipped' if skipped else ''} in {took:.1f}s")
    slow = [r for r in sorted(rows, key=lambda r: -r[3])[:5] if r[3] >= 10]
    if slow:
        print("slowest: " + ", ".join(f"{r[1]} {r[3]:.0f}s" for r in slow))
    if skipped:
        print("skipped:")
        for why in dict.fromkeys(r[2] for r in skipped):
            names = [r[1] for r in skipped if r[2] == why]
            print(f"  {why} ({len(names)}): {', '.join(names)}")
    many = a.max_skips is not None and len(skipped) > a.max_skips
    if many:
        print(failed("too many tests skipped", f"{len(skipped)} skipped, at most {a.max_skips} may be (--max-skips): the "
                     "list above says what is missing here"), end="")
    if bad:
        print("failed:\n  " + "\n  ".join(r[1] for r in bad))
    return 1 if bad or many or not rows else 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m tests.run_all", description="Run the test suite (no pytest needed).")
    p.add_argument("filter", nargs="*", help="run only the tests whose file.name contains one of these")
    p.add_argument("-j", dest="jobs", default="1", metavar="N", help="processes at a time (auto: one per core)")
    p.add_argument("--max-skips", type=int, metavar="N", help="fail when more than N tests are skipped")
    p.add_argument("--limit", type=float, default=900, metavar="S", help="seconds one test may take (0: no limit)")
    p.add_argument("--list", action="store_true", help="print the names of the tests, run nothing")
    p.add_argument("--files", help="only these files (test_a,test_b), in this order")
    p.add_argument("--tell", help=argparse.SUPPRESS)         # a process of -j: the file it writes its rows to
    a = p.parse_intermixed_args(sys.argv[1:] if argv is None else argv)
    a.stopped = False
    files = a.files.split(",") if a.files else sorted(f.stem for f in HERE.glob("test_*.py"))
    n, t0 = (os.cpu_count() or 1) if a.jobs == "auto" else int(a.jobs), time.time()
    if a.tell:
        with open(a.tell, "a", encoding="utf-8") as f:
            rows = here(files, a, lambda *row: print(json.dumps(row), file=f, flush=True))
        code = int(any(r[0] == "FAIL" for r in rows))
    else:
        stray = HERE.parent / "ecadlib_workspace"            # where ecadlib works when no --workspace is given
        had = stray.exists()
        rows = split(files, n, a) if n > 1 else here(files, a)
        if stray.exists() and not had:                      # the next run, and a developer's ecadlib, would work in it
            rows.append(("FAIL", stray.name, "a test left this folder in the checkout: give it --workspace or in_dir(d)", 0.0))
            print(failed(*rows[-1][1:3]), end="")
        code = report(rows, a, time.time() - t0)
    if argv is None:                    # run as a program: a thread a test left running can hang the end of it too
        watch(a.limit)
    return code


if __name__ == "__main__":
    faulthandler.enable()               # a crash in C code says where
    sys.exit(main())
