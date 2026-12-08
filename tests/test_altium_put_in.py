"""MCP altium_put_in: an assistant hands parts to the Altium open on this PC through the installed ecadlib menu's own
job mechanism (ecadlib.altium_menu.put_in): a job made as the dialog makes one (from=mcp), run as run-job runs it,
left as Keep working leaves it, and wake asks Altium to run FinishBackgroundJob, which asks the person first.
python3 -m tests.test_altium_put_in. Nothing here runs Altium: Windows is passed in (nt=True), run-job and wake are
fakes, the .pas is checked as text."""
import re
from pathlib import Path

from ecadlib import altium_forms as AF, altium_menu as AM
from ecadlib.app import Workspace
from tests.fixtures_lite import lite


def _routine(text, name):
    m = re.search(rf"(?ms)^(Procedure|Function) {name}\b.*?^End;", text)
    assert m, name
    return m.group(0)


def _setup(tmp_path, a365=False):
    """An MCP workspace, a menu folder built by ecadlib (its own workspace and library folder) and the settings that
    name it, as Add to Altium records them."""
    ws = Workspace(tmp_path / "mcp_ws", offline=True)
    menu = tmp_path / "menu"
    AM.build(menu, workspace=str(tmp_path / "menu_ws"), library=str(tmp_path / "lib"), offline=True)
    if a365:
        (tmp_path / "menu_ws").mkdir(exist_ok=True)
        (tmp_path / "menu_ws" / "ecadlib.toml").write_text('[altium365]\nworkspace = "https://acme.365.altium.com"\n',
                                                           encoding="utf-8")
    settings = {"installed": {"altium_menu": str(menu / AM.PROJECT)}}
    return ws, menu, settings


def _fake_run(status="ready", install="C:\\lib\\ecadlib.DbLib", seen=None):
    def run(job):
        req = dict(AM.read_ini(Path(job) / "request.ini")["request"])
        if seen is not None:
            seen.append(req)
        res = {"status": status, "message": f"{req.get('mpn') or 'BOM'} is {status}", "part": "LM358DR",
               "install": install}
        AM.write_result(Path(job) / "result.ini", res)
        return res
    return run


def _fake_wake(marks=("finished.txt",), result=None, calls=None):
    def wake(job, **kw):
        if calls is not None:
            calls.append((Path(job), kw))
        for m in marks:
            (Path(job) / m).write_text(m)
        return result or {"status": "ok", "message": "Altium put the result in"}
    return wake


def _waiting(menu):
    f = menu / "waiting.txt"
    return [l for l in f.read_bytes().decode("utf-8").split("\r\n") if l] if f.is_file() else []


@lite
def test_only_on_windows(tmp_path):
    ws, menu, settings = _setup(tmp_path)
    called = []
    r = AM.put_in(ws, mpn="LM358DR", nt=False, settings=settings, run=called.append, wake_fn=called.append)
    assert r["status"] == "not_windows" and called == [] and not (menu / "jobs").exists(), r


@lite
def test_only_the_menu_the_setup_names(tmp_path):
    ws, menu, settings = _setup(tmp_path)
    called = []
    kw = dict(nt=True, run=called.append, wake_fn=called.append)
    r = AM.put_in(ws, mpn="LM358DR", settings={}, **kw)
    assert r["status"] == "menu_not_installed" and "Add to Altium" in r["message"], r
    r = AM.put_in(ws, mpn="LM358DR", settings={"installed": {"altium_menu": str(tmp_path / "gone" / AM.PROJECT)}}, **kw)
    assert r["status"] == "menu_not_installed" and "gone or incomplete" in r["message"], r
    r = AM.put_in(ws, mpn="LM358DR", settings={"installed": {"altium_menu": str(menu / "other.PrjScr")}}, **kw)
    assert r["status"] == "menu_not_installed", r                   # only the menu's own project names a folder
    old = (menu / AM.UNIT).read_text(encoding="utf-8").replace(AM.PUT_IN_MARK, "Asked(J, 'x') = 'y'")
    (menu / AM.UNIT).write_text(old, encoding="utf-8")              # an older menu would put it in without asking
    r = AM.put_in(ws, mpn="LM358DR", settings=settings, **kw)
    assert r["status"] == "menu_outdated" and "altium-menu build" in r["message"] and called == [], r
    assert not (menu / "jobs").exists()


@lite
def test_settings_from_install_menu_name_the_folder(tmp_path):
    menu = tmp_path / "menu"
    AM.build(menu)
    assert AM.installed_menu() is None                              # @lite: this test's own settings folder
    AM.record_installed_menu(menu)
    assert AM.installed_menu() == menu.resolve()


@lite
def test_one_part_goes_to_altium_as_the_menu_would(tmp_path):
    ws, menu, settings = _setup(tmp_path)
    seen, calls = [], []
    r = AM.put_in(ws, mpn="LM358DR", manufacturer="TI", nt=True, settings=settings, run=_fake_run(seen=seen),
                  wake_fn=_fake_wake(calls=calls))
    assert r["status"] == "put_in" and "you said yes there" in r["message"], r
    job = menu / "jobs" / r["job"]
    assert AM.JOB_ID_RE.match(r["job"]) and job.is_dir()
    req = seen[0]
    assert req["action"] == "add-part" and req["from"] == "mcp" and req["mpn"] == "LM358DR" and req["title"] == "LM358DR"
    assert req["manufacturer"] == "TI" and req["config"] == str(menu / AM.INI) and req["dialog"] == "1"
    assert (job / "request.ini").read_bytes().startswith(b"\xff\xfe")     # UTF-16 with a BOM, as TIniFile reads it
    assert (job / "exit.txt").is_file() and (job / "background.txt").is_file()
    assert _waiting(menu) == [str(job)]
    assert calls == [(job, {"patience_s": AM.PUT_IN_PATIENCE_S})]
    assert r["menu_workspace"] == str((tmp_path / "menu_ws").resolve()) and r["same_workspace"] is False


@lite
def test_a_bom_in_the_workspace_fills_the_library(tmp_path):
    ws, menu, settings = _setup(tmp_path)
    bom = ws.root / "uploads" / "board.csv"
    bom.write_text("Designator,Qty,Mfr. Part #\nU1,1,LM358DR\n", encoding="utf-8")
    seen = []
    r = AM.put_in(ws, bom="uploads/board.csv", nt=True, settings=settings, run=_fake_run(seen=seen),
                  wake_fn=_fake_wake())
    assert r["status"] == "put_in" and seen[0]["action"] == "fill" and seen[0]["project"] == str(bom.resolve()), (r, seen)
    outside = tmp_path / "elsewhere.csv"
    outside.write_text("x", encoding="utf-8")
    for bad in (str(outside), "../elsewhere.csv", "uploads/none.csv"):
        try:
            AM.put_in(ws, bom=bad, nt=True, settings=settings, run=_fake_run(), wake_fn=_fake_wake())
        except ValueError:
            continue
        raise AssertionError(bad)


@lite
def test_altium_closed_or_busy_leaves_the_job_waiting_and_job_asks_again(tmp_path):
    ws, menu, settings = _setup(tmp_path)
    r = AM.put_in(ws, mpn="LM358DR", nt=True, settings=settings, run=_fake_run(),
                  wake_fn=_fake_wake(marks=(), result={"status": "waiting", "reason": "closed"}))
    assert r["status"] == "altium_closed" and "never starts Altium" in r["message"], r
    job = menu / "jobs" / r["job"]
    assert _waiting(menu) == [str(job)] and not (job / "finished.txt").exists()
    r2 = AM.put_in(ws, job=r["job"], nt=True, settings=settings, run=None,
                   wake_fn=_fake_wake(marks=(), result={"status": "waiting", "reason": "busy"}))
    assert r2["status"] == "altium_busy" and r2["job"] == r["job"], r2
    ran = []
    r3 = AM.put_in(ws, job=r["job"], nt=True, settings=settings, run=ran.append, wake_fn=_fake_wake())
    assert r3["status"] == "put_in" and ran == [] and _waiting(menu) == [str(job)], r3   # asked again, not run again
    r4 = AM.put_in(ws, job=r["job"], nt=True, settings=settings, run=ran.append, wake_fn=ran.append)
    assert r4["status"] == "put_in" and ran == [], r4                          # finished: Altium is not asked twice
    for bad in ("../x", "20260101-000000-1", r["job"] + "x"):
        try:
            AM.put_in(ws, job=bad, nt=True, settings=settings, wake_fn=ran.append)
        except ValueError:
            continue
        raise AssertionError(bad)


@lite
def test_a_menu_job_is_not_an_assistants_to_ask_about(tmp_path):
    ws, menu, settings = _setup(tmp_path)
    job = menu / "jobs" / "20261201-101010-7"
    job.mkdir(parents=True)
    AM.write_result(job / "request.ini", {"action": "add-part", "mpn": "X"}, section="request")
    (job / "background.txt").write_text("background.txt")
    try:
        AM.put_in(ws, job=job.name, nt=True, settings=settings, wake_fn=_fake_wake())
    except ValueError as e:
        assert "altium_put_in" in str(e)
    else:
        raise AssertionError("a job the dialog made was taken")


@lite
def test_no_in_altium_is_reported(tmp_path):
    ws, menu, settings = _setup(tmp_path)
    r = AM.put_in(ws, mpn="LM358DR", nt=True, settings=settings, run=_fake_run(),
                  wake_fn=_fake_wake(marks=("skipped.txt", "finished.txt")))
    assert r["status"] == "declined" and "No" in r["message"], r


@lite
def test_nothing_to_install_does_not_bother_altium(tmp_path):
    ws, menu, settings = _setup(tmp_path)
    for status in ("held", "error"):
        woke = []
        r = AM.put_in(ws, mpn="LM358DR", nt=True, settings=settings, run=_fake_run(status=status, install=""),
                      wake_fn=woke.append)
        assert r["status"] == ("nothing_to_install" if status == "held" else "error") and woke == [], r
        assert "Nothing was handed to Altium" in r["message"] and r["result"]["status"] == status
        job = menu / "jobs" / r["job"]
        assert (job / "finished.txt").is_file() and not (job / "background.txt").exists()
    woke = []
    r = AM.put_in(ws, mpn="LM358DR", nt=True, settings=settings, run=_fake_run(status="error"), wake_fn=woke.append)
    assert r["status"] == "error" and woke == [], r            # the dialog installs nothing on an error either
    assert _waiting(menu) == []


@lite
def test_never_an_altium_365_release(tmp_path):
    ws, menu, settings = _setup(tmp_path, a365=True)
    called = []
    r = AM.put_in(ws, mpn="LM358DR", nt=True, settings=settings, run=called.append, wake_fn=called.append)
    assert r["status"] == "altium365" and "altium365_push" in r["message"] and called == [], r
    assert not (menu / "jobs").exists()


@lite
def test_one_of_mpn_bom_job(tmp_path):
    ws, menu, settings = _setup(tmp_path)
    for kw in ({}, {"mpn": "A", "bom": "b.csv"}, {"mpn": "x;del *"}):
        try:
            AM.put_in(ws, nt=True, settings=settings, run=_fake_run(), wake_fn=_fake_wake(), **kw)
        except ValueError:
            continue
        raise AssertionError(kw)


@lite
def test_waiting_list_is_appended_in_its_own_encoding(tmp_path):
    here = tmp_path
    (here / "waiting.txt").write_bytes(b"C:\\m\\jobs\\old")             # Altium's line, no line break at the end
    AM.add_waiting(here, "C:\\m\\jobs\\new")
    assert (here / "waiting.txt").read_bytes() == b"C:\\m\\jobs\\old\r\nC:\\m\\jobs\\new\r\n"
    (here / "waiting.txt").write_bytes(b"\xff\xfe" + "C:\\m\\jobs\\old\r\n".encode("utf-16-le"))
    AM.add_waiting(here, "C:\\m\\jobs\\new")
    assert (here / "waiting.txt").read_bytes().decode("utf-16") == "C:\\m\\jobs\\old\r\nC:\\m\\jobs\\new\r\n"


@lite
def test_request_ini_is_what_run_job_reads(tmp_path):
    """The real run-job on the request.ini put_in writes: an unknown part offline is an error, and nothing is handed
    to Altium."""
    ws, menu, settings = _setup(tmp_path)
    woke = []
    r = AM.put_in(ws, mpn="ZZNOSUCHPART-9Q", nt=True, settings=settings, wake_fn=woke.append)
    assert r["status"] in ("error", "nothing_to_install") and woke == [], r
    assert (menu / "jobs" / r["job"] / "result.ini").is_file()
    assert (tmp_path / "menu_ws" / AM.MENU_BOM).is_file()             # the menu's own workspace, as the menu does


def test_finish_background_job_asks_first_for_an_assistants_job():
    menu, dialog = AM.pas_text(), AF.dialog_pas_text()
    assert AM.PUT_IN_MARK in menu
    fin = _routine(menu, "FinishBackgroundJob")
    assert fin.index(AM.PUT_IN_MARK) < fin.index("ConfirmNoYes") < fin.index("OpenFinished(J)")
    assert fin.index("MarkJob(J, 'skipped.txt')") < fin.index("MarkJob(J, 'finished.txt')")
    opened = _routine(dialog, "OpenDialog")                           # the next menu entry's No is reported too
    assert opened.index("MarkJob(J, 'skipped.txt')") < opened.index("MarkJob(J, 'finished.txt')")
    from ecadlib import altium_native as AN
    files = {AM.UNIT: menu, AF.DIALOG_UNIT: dialog, AF.DIALOG_FORM: AF.dialog_dfm_text(), AN.UNIT: AN.pas_text()}
    assert AM.project_problems(files) == [], AM.project_problems(files)


def test_put_in_uses_job_kinds_the_dialog_finishes():
    dialog = AF.dialog_pas_text()
    for act in AM.PUT_IN_ACTIONS:
        assert act in AM.ACTIONS and f"StartJob('{act}')" in dialog


@lite
def test_wake_says_why_it_is_waiting(tmp_path):
    job = tmp_path / "menu" / "jobs" / "20261201-000000-1"
    job.mkdir(parents=True)
    (job / "background.txt").write_text("background.txt")
    assert AM.wake(job, x2="", sleep=lambda s: None)["reason"] == "closed"


@lite
def test_mcp_tool(tmp_path):
    from ecadlib import mcp_server as M
    t = next(t for t in M.TOOLS if t["name"] == "altium_put_in")
    assert "yes" in t["description"] and "never starts Altium" in t["description"]
    assert t["annotations"]["destructiveHint"] and not t["annotations"]["readOnlyHint"]
    assert "altium_put_in" not in M.CORE and "altium_put_in" in M.tool_names("all")
    assert "bom" in M.PATH_ARGS and "altium_put_in" in M.INSTRUCTIONS
    ws = Workspace(tmp_path / "ws", offline=True)
    if AM.os.name != "nt":
        assert M.call_tool(ws, "altium_put_in", {"mpn": "LM358DR"})["status"] == "not_windows"
    else:                                                           # @lite: no menu in this test's settings
        assert M.call_tool(ws, "altium_put_in", {"mpn": "LM358DR"})["status"] == "menu_not_installed"


if __name__ == "__main__":
    import sys
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for f in fns:
        f()
    print(f"{len(fns)} passed", file=sys.stderr)
