"""release_check.md says why the datasheet reader built nothing, when it tried.

MCP test 2026-12-15: MCP1725 (its two reads disagreed), ESP32-S3-MINI-1 (its read failed a count check) and R-78E
(the datasheet prints no pad size) were held with only "There is no symbol for this part yet. Next: ... let the
datasheet reader draw one": the reader had already tried, and why it built nothing was in review.md alone."""
import json

from ecadlib import release_check as RC
from tests.fixtures_lite import lite

DISAGREE = ("cross-check disagrees, nothing written: second read (your assistant): body length read 3 mm, second read "
            "2 mm")
FAILED = ("datasheet: failed (DatasheetError: no footprint: the datasheet read left drill, land_diameter unresolved "
          "(pads[0] (pad 1): no size (give w and h, or d)))")
NO_MODEL = ["files: no symbol model (.SchLib)", "files: no footprint model (.PcbLib)"]


def _item(name, review=(), tried=()):
    return {"name": name, "status": "held", "hold_reasons": NO_MODEL,
            "librarian": {"tried": list(tried), "review": list(review), "notes": []}}


def _row(name):
    return {"name": name, "status": "held", "result": "held", "symbol_source": "", "footprint_source": "",
            "height_mm": "", "failures": "; ".join(NO_MODEL), "warnings": "", "allowed": ""}


@lite
def test_the_held_part_says_why_the_reader_built_nothing(tmp_path):
    plan = tmp_path / "plan.json"
    items = [_item("DFN-PART", review=[DISAGREE], tried=["datasheet reader: held, the cross-check disagrees"]),
             _item("SIP-PART", tried=[FAILED]), _item("NEW-PART", tried=["datasheet: no datasheet URL known"])]
    plan.write_text(json.dumps(items), encoding="utf-8")
    RC.write_report([_row(i["name"]) for i in items], tmp_path / "release_check", plan)
    md = (tmp_path / "release_check.md").read_text(encoding="utf-8")
    part = lambda n: md.split(f"### {n}")[1].split("###")[0]
    dfn, sip, new = part("DFN-PART"), part("SIP-PART"), part("NEW-PART")
    assert "disagree on body length (3 mm vs 2 mm)" in dfn and "Have ecadlib read its datasheet" not in dfn, dfn
    assert dfn.index("disagree on body length") < dfn.index("There is no symbol")
    assert "drill, land_diameter unresolved" in sip and "Have ecadlib read its datasheet" not in sip, sip
    assert "Try again later" not in sip, sip
    # a part the reader never got to for want of a link: where the link goes
    assert "Add a link to its datasheet in a BOM column named Datasheet" in new, new
    # and the CSV keeps its columns
    head = (tmp_path / "release_check.csv").read_text(encoding="utf-8-sig").splitlines()[0]
    assert head.split(",") == list(_row("x")), head
