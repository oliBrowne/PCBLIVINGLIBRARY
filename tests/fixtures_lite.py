"""tmp_path / monkeypatch for plain test functions: tests.run_all calls tests with no arguments and CI has no pytest.
    @lite
    def test_x(tmp_path, monkeypatch): ...
The wrapper takes no arguments, so pytest and tests.run_all both call it as is."""
import contextlib, functools, inspect, os, shutil, stat, tempfile, unittest
from pathlib import Path

_MISSING = object()


def skip(why):
    """This test cannot run here: a program, an optional package or the right system is missing. tests.run_all and pytest
    say `skip` with the reason and count it; a plain `return` would be counted as a test that passed. Not for a core
    dependency of ecadlib: without one the install is broken, and the test must fail."""
    raise unittest.SkipTest(why)


class MonkeyPatch:
    def __init__(self):
        self._undo = []

    def setattr(self, obj, name, value):
        old = getattr(obj, name, _MISSING)
        self._undo.append(lambda: delattr(obj, name) if old is _MISSING else setattr(obj, name, old))
        setattr(obj, name, value)

    def setenv(self, name, value):
        old = os.environ.get(name)
        self._undo.append(lambda: os.environ.pop(name, None) if old is None else os.environ.__setitem__(name, old))
        os.environ[name] = str(value)

    def chdir(self, path):
        old = os.getcwd()
        self._undo.append(lambda: os.chdir(old))
        os.chdir(path)

    def undo(self):
        while self._undo:
            self._undo.pop()()


def lite(fn):
    names = list(inspect.signature(fn).parameters)

    def run():
        mp = MonkeyPatch()
        _SCOPES.append([])
        home = tempfile.mkdtemp(prefix="ecadlib-home-")     # its own settings folder: no file this computer keeps
        mp.setenv("ECADLIB_HOME", home)                     # there (the A365 publishers file, R-FX18-3) carries over
        try:                                                # from an earlier test in the same process
            with tempfile.TemporaryDirectory() as d:
                got = {"tmp_path": Path(d), "monkeypatch": mp}
                try:
                    return fn(**{n: got[n] for n in names})
                finally:
                    mp.undo()
        finally:
            mp.undo()
            _close(_SCOPES.pop())
            rmtree(home)
    run.__name__, run.__doc__, run.__module__ = fn.__name__, fn.__doc__, fn.__module__
    return run


def no_scan(fn):
    """For a test that stands made-up page texts in for a PDF's (data b"%PDF"): there are no pages to look at, so
    pin_sources.scanned, which asks whether a page is a scan and refuses what it cannot open, says that none is."""
    @functools.wraps(fn)
    def run(*args, **kw):
        from ecadlib import pin_sources as PS
        real, PS.scanned = PS.scanned, lambda data, pages, names=(): None
        try:
            return fn(*args, **kw)
        finally:
            PS.scanned = real
    return run


def fresh_home(fn):
    """Run the test with its own ecadlib settings folder (ECADLIB_HOME): this computer's Altium 365 publishers file
    (change_gate.computer_publishers_file, R-FX18-3) lives there, and another test's plan folders, alive until the run
    ends, would otherwise claim the same workspace components. Goes under @lite; keeps the test's signature."""
    import functools

    @functools.wraps(fn)
    def run(*a, **k):
        old = os.environ.get("ECADLIB_HOME")
        d = tempfile.mkdtemp(prefix="ecadlib-home-")
        os.environ["ECADLIB_HOME"] = d
        try:
            return fn(*a, **k)
        finally:
            if old is None:
                os.environ.pop("ECADLIB_HOME", None)
            else:
                os.environ["ECADLIB_HOME"] = old
            rmtree(d)
    return run


# ---------------------------------------------------------------- temp folders a test removes (R-G2-8)
_SCOPES = []            # one list per running test (lite / cleans): the scratch folders it made


def rmtree(path):
    """shutil.rmtree that also removes read-only files (Windows refuses them) and never raises."""
    for d, _, files in os.walk(path):
        for f in files:
            try:
                os.chmod(os.path.join(d, f), stat.S_IREAD | stat.S_IWRITE)
            except OSError:
                pass
    shutil.rmtree(path, ignore_errors=True)


def _close(dirs):
    for d in dirs:
        rmtree(d)


def scratch(prefix="ecadlib-test-", keep=False):
    """A new temp folder (Path), removed when the running test ends (one run by `lite` or `cleans`). keep=True, or
    outside a test: removed with the run's temp root when the run ends (tests/__init__.py), for a folder made once and
    shared by later tests (a cached demo library)."""
    d = Path(tempfile.mkdtemp(prefix=prefix))
    if _SCOPES and not keep:
        _SCOPES[-1].append(d)
    return d


def cleans(fn):
    """fn (a test taking no arguments), removing the scratch folders it made when it ends, passed or failed."""
    if getattr(fn, "_cleans", False):
        return fn

    def run():
        _SCOPES.append([])
        try:
            return fn()
        finally:
            _close(_SCOPES.pop())
    run.__name__, run.__doc__, run.__module__, run._cleans = fn.__name__, fn.__doc__, fn.__module__, True
    return run


def clean_all(ns):
    """Wrap every test function a module defines (no arguments) with `cleans`: clean_all(globals()) at its end."""
    for name, fn in list(ns.items()):
        if (name.startswith("test_") and inspect.isfunction(fn) and fn.__module__ == ns.get("__name__")
                and not inspect.signature(fn).parameters):
            ns[name] = cleans(fn)


def released_anyway(items, base=".", who="--allow"):
    """Test parts a person released anyway (release-check --allow): each `ready` item's release-check failures, as the
    check finds them now, are covered, so the publishers (which run the check again) send it. A file that does not read
    back cannot be covered. For tests about something else than the release check. Returns items."""
    import datetime
    from ecadlib import release_check as RC, rules as RU
    assert not (Path(base) / "pyproject.toml").is_file(), "released_anyway would write a ledger into the repo: pass the test's folder, or use in_dir(d)"
    rules = RU.resolve(None, base)              # the rules the publishers use: ecadlib.toml found from the plan
    named = []
    for it in items:
        if it.get("status", "ready") == "ready":
            fails = [f"{r}: {m}" for r, m in RC.check_item(it, base, rules)[0] if r not in RC.UNFIXABLE]
            if fails:
                it["allow"] = {"by": who, "date": datetime.date.today().isoformat(), "failures": fails}
                named.append(it["name"])
    # security review 2026-11-23 (2.4): an allow block counts only with its line in the library's ledger, so the
    # fixture writes that line too (into `base`, where the publishers look: pass the test's own folder, or be in it)
    RC.record_allow(items, base, named, "", "a test part released anyway", via="tests.fixtures_lite")
    return items


@contextlib.contextmanager
def in_dir(d):
    """Run a block with `d` as the current folder (a publisher given no library folder looks for the ledger here)."""
    old = os.getcwd()
    os.chdir(d)
    try:
        yield
    finally:
        os.chdir(old)


PERSON = "Test Person <person@example.com>"


def person_confirms(ws_root, user=PERSON, reason="checked against the datasheet"):
    """What the person does with `ecadlib confirm ID` for every request an MCP call left waiting in the workspace
    (security review 2026-11-23, 2.3: a release anyway, a sign-off or a paid run asked for over MCP is theirs to
    grant). -> [confirm.grant's result per request]"""
    from ecadlib import confirm as CF
    return [CF.grant(ws_root, r["id"], user, reason, log=lambda *a, **k: None) for r in CF.pending(ws_root)]


def mcp_in_turn(ws, msgs):
    """Messages (dicts, or raw lines) sent to the stdio MCP server one by one, each after the answer to the one before, as
    a client does when a call needs the last one's result (calls sent together run together) -> the answers."""
    import io, json
    from ecadlib import mcp_server as M
    out = io.BytesIO()
    for m in msgs:
        M.serve(ws, io.BytesIO((m if isinstance(m, bytes) else json.dumps(m).encode()) + b"\n"), out)
    return [json.loads(ln) for ln in out.getvalue().decode("utf-8").splitlines()]


def confirmed_call(ws, name, args, user=PERSON, reason="checked against the datasheet"):
    """An MCP tool call only the person can grant: it must be refused first (confirm.NeedsPerson), is then granted
    as the person, and made again -> its result."""
    from ecadlib import confirm as CF, mcp_server as M
    try:
        M.call_tool(ws, name, args)
    except CF.NeedsPerson:
        person_confirms(ws.root, user, reason)
        return M.call_tool(ws, name, args)
    raise AssertionError(f"{name} ran on the caller's own approval")


# the demo parts held until a person looks: two family-table pinouts, and the LED whose package only the BOM names
# (2026-12-06: no part search confirms it offline)
DEMO_PINOUTS = ("AMS1117-3.3", "AO3401A", "KT-0603R")


def built_right(item):
    """A plan item that is ready, or held for nothing but its package being only the BOM's word (since 2026-12-06
    librarian.package_unconfirmed holds a part with a part number whose package no part search, part-number code or
    KiCad pair confirms; the offline tests have no part search). For tests about what was built, not that hold."""
    why = item.get("hold_reasons") or []
    return item.get("status") == "ready" or (item.get("status") == "held" and bool(why)
                                             and all("package: only this BOM says" in r for r in why))


DEMO_PACKAGE = ("KT-0603R",)     # the demo part whose package only the BOM names (held since 2026-12-06)


def demo_released(out, cwd=None, parts=DEMO_PINOUTS):
    """`ecadlib demo -o out` as a librarian leaves it after the review: the two family-table pinouts and the LED's
    package checked and released anyway (release-check --allow, by a reviewer), then the demo run again so its exports
    carry them. Every part but CH340C is then released, as in the demo before those parts were held. parts:
    DEMO_PACKAGE releases only the LED (the demo's 4 ready parts of before 2026-12-06). -> the plan's folder"""
    import subprocess, sys
    run = lambda *a: subprocess.run([sys.executable, "-m", *a], cwd=cwd, capture_output=True, text=True, timeout=300)
    assert run("ecadlib", "demo", "-o", str(out)).returncode == 0
    lib = Path(out) / "librarian" / "demo_bom_demo"
    r = run("ecadlib.release_check", str(lib / "plan.json"), *[x for n in parts for x in ("--allow", n)],
            "--user", "Demo Reviewer <reviewer@example.com>", "--reason", "pinouts and packages checked against the datasheets")
    left = 7 - 3 - len(parts)                                # 3 parts are ready by themselves
    assert r.returncode == 2 and f"{left} held" in r.stdout, r     # 2: CH340C stays held (the demo has no symbol for it)
    assert run("ecadlib", "demo", "-o", str(out)).returncode == 0
    return lib
