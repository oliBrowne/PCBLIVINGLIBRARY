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

