"""Audit 2026-12-21, usability: what a run, its review and its errors say to an engineer who does not know ecadlib (U6,
U8, U9, U15, U18, U19). Words only: which parts are released is not touched by anything tested here.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_usability"""
from ecadlib import firstrun as F, messages as M
from tests.fixtures_lite import lite


# ------------------------------------------------------------------ U8: the advice never switches the part number rule off
def _held(why, n=3, **kw):
    return [{"part": f"P{i}", "status": "held", "why": why, "tried": "", **kw} for i in range(n)]


def test_u8_the_run_never_advises_to_stop_asking_for_the_part_number():
    """Taking the part number out of the required fields releases parts nothing identifies (2,185 in 360 real BOMs)."""
    both = "fields: Manufacturer Part Number is empty; fields: Description is empty"
    for why, rules in ((both, None), ("fields: Manufacturer Part Number is empty", None),
                       ("fields: MPN is empty; fields: Description is empty", {"parameters": {"names": {
                           "Manufacturer Part Number": "MPN"}}})):
        (msg, fix), = F.blockers(_held(why), rules)
        assert msg.startswith("3 parts are held only because of"), msg
        assert "required" not in fix and "take" not in fix, fix
        assert fix.startswith("add ") and "to the BOM" in fix, fix
    (_, fix), = F.blockers(_held("fields: Description is empty"))              # the description names no part: still said
    assert fix.endswith("or take Description out of [parameters] required in ecadlib.toml"), fix
