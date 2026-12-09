"""Page numbers a read is told about are the datasheet's own, and the read is shown which page is which (e2e
2026-12-07: a not_built reason cited "page 93" for a read of 6 pages; the land page was the read's page-06.png, but
nothing told the assistant that page-06 is the datasheet's page 93)."""
import json
import tempfile
from pathlib import Path

from ecadlib import datasheet as D, ds_assistant as DA, mcp_server as M
from tests import test_datasheet_batch as TB, test_ds_assistant as TA, test_ds_route as TR

URL = "https://a/ldo.pdf"
ASSIST = {"datasheet": {"reader": "assistant"}}


def _read(d, data):
    with TB.patched(TA._api()):
        rd = TR.reader(d, {URL: data}, rules=ASSIST)
        return rd.read_now(rd.job("TESTLDO-H33TRG1", [(URL, "BOM")], "SOT-223-3_TabPin2"))


def test_the_land_page_a_reason_cites_is_one_the_read_was_shown_as_that_page():
    data = TR.pdf_lines(TR.ldo_pages())
    with tempfile.TemporaryDirectory() as d:
        try:
            _read(d, data)
            raise AssertionError("no AssistantPending")
        except D.AssistantPending:
            pass
        base = DA.root(Path(d) / "out")
        (f,) = [p for p in base.iterdir() if p.is_dir()]
        info = DA.describe(base, f)
        dp = info["datasheet_pages"]
        assert len(dp) == info["pages"] < 30 and dp == sorted(dp) and 19 in dp, info    # a few picked pages
        req = (f / "request.md").read_text(encoding="utf-8")
        k = dp.index(19) + 1
        assert f"- page-{k:02d}.png (datasheet page 19)" in req, req[:1500]
        (f / "answer.json").write_text(json.dumps(TR.GOOD), encoding="utf-8")         # a QFN read with no land
        res = _read(d, data)
        why = D.land_unread(res["spec"], res["sidecar"].get("land_pages"))
        assert why and "(page 19)" in why, why                                       # the datasheet's own number
        # ... and the assistant was handed that page labelled with it
        text = "\n".join(b["text"] for b in M._handout(DA.handout(base, f.name, pages=[k])).blocks
                         if b.get("type") == "text")
        assert f"page-{k:02d}.png (datasheet page 19):" in text and f"Pages sent here: {k} (datasheet page 19)" in text, text[:2000]
        assert f"--- page {k} (datasheet page 19) ---" in text and "cite a page by its number here" in text


def test_the_feedback_turn_names_the_page_as_the_model_was_sent_it():
    assert D._as_sent([93], [5, 6, 7, 91, 92, 93]) == "page 6 of the attached PDF (datasheet page 93)"
    assert D._as_sent([3], 0) == D._as_sent([3], None) == "page 3"                  # the whole PDF: one number
    assert D._as_sent([12], 10) == "page 2 of the attached PDF (datasheet page 12)"
    assert D._as_sent([50], [1, 2]) == "page 50"                                    # not sent: never a wrong index
    with tempfile.TemporaryDirectory() as d:
        rd = TR.reader(d, {})
        rd._land_pages = lambda job: [93]
        spec = {"package_type": "qfn", "pin_count": 16}
        (why,) = rd._land_left_out({"offset": [5, 6, 7, 91, 92, 93], "url": "https://example.com/x.pdf"}, {"spec": spec})
        assert why.startswith("land pattern: page 6 of the attached PDF (datasheet page 93) prints"), why


def test_a_second_read_maps_its_own_page_order_not_the_first_reads():
    pdf = TR.pdf_lines([["a"], ["b"], ["c"]])
    assert DA.datasheet_pages({"key": "check-x", "offset": [4, 9, 12], "sent_pages": [12, 9, 4]}, pdf) == [12, 9, 4]
    assert DA.datasheet_pages({"key": "check-x", "offset": [4, 9, 12]}, pdf) is None     # not this read's pages
    assert DA.datasheet_pages({"key": "k", "offset": [4, 9, 12]}, pdf) == [4, 9, 12]
    assert DA.datasheet_pages({"key": "k", "offset": [1, 2, 3]}, pdf) is None            # numbered as the datasheet
    assert DA.datasheet_pages({"key": "k", "offset": [4, 9]}, pdf) is None                # does not match sent.pdf
    assert DA.datasheet_pages({"key": "k", "offset": 2}, pdf) == [3, 4, 5]
