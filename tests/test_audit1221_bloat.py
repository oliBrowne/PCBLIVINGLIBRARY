"""Audit of 2026-12-21, group bloat: what taking code out, and looking at the names that are left, turned up."""
import io, json
from contextlib import redirect_stderr, redirect_stdout

from tests.fixtures_lite import lite


@lite
def test_project_check_of_an_altium_project_starts(tmp_path, monkeypatch):
    """`ecadlib project check BOARD.PrjPcb` ended in "internal error (ImportError: cannot import name 'usercfg')" from
    its first day: the module is called userconfig."""
    from ecadlib import project_check as PC
    seen = []
    monkeypatch.setattr(PC, "check_altium", lambda path, client, ws, library=None: seen.append((path, type(client).__name__, ws)) or {"held": []})
    monkeypatch.setenv("NEXAR_TOKEN", "")
    board, ws = str(tmp_path / "board.PrjPcb"), "https://acme.365.altium.com"

    def run(*more):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            return PC.main(["check", board, "--json", *more]), out.getvalue(), err.getvalue()
    code, _, err = run()
    assert code == 2 and "--workspace URL" in err, err
    code, _, err = run("--workspace", ws)
    assert code == 2 and "NEXAR_TOKEN" in err and not seen, err
    monkeypatch.setenv("NEXAR_TOKEN", "a-token")
    code, out, err = run("--workspace", ws)
    assert (code, json.loads(out), seen) == (0, {"held": []}, [(board, "Nexar", ws)]), err
