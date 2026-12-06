"""The BOM description's package words steer the datasheet read when the footprint name says nothing (clear-rate run
2026-12-01: with no Footprint column the read's package hint was the part number, so STM32G071RBT6 was sent its
WLCSP25 and UFQFPN48 pages for an "LQFP-64" part), and TI's "GENERIC PACKAGE VIEW" page of another package is no
longer taken for this one's drawing."""
import json

from ecadlib import librarian as L, ds_route as DR, ds_assistant as DA
from tests.fixtures_lite import lite


def test_description_package_words():
    d = lambda s, fp="STM32G071RBT6": L.description_package({"description": s}, {}, fp)
    assert d("Cortex-M0+ MCU, LQFP-64") == "LQFP-64"
    assert d("FRAM MCU with CapTIvate, VQFN-32 (RHB)") == "VQFN-32 (RHB)"
    assert d("buck converter, SO-8 PowerPAD (DDA)") == "SO-8 PowerPAD (DDA)"
    assert d("USB Type-C receptacle, USB 2.0, SMT") == ""              # no package named: nothing added
    assert d("RS-232 transceiver, TSSOP-16", "Package_SO:TSSOP-16_4.4x5mm_P0.65mm") == ""   # the footprint says it


class FakeReader:
    def __init__(self, answered_hints=()):
        self.asked, self.done = [], set(answered_hints)

    def job(self, part, urls, hint, **kw):
        self.asked.append(hint)
        return {"key": hint, "package": hint}

    def answered(self, job):
        return job["key"] in self.done


ITEM = {"name": "STM32G071RBT6", "description": "Cortex-M0+ MCU, LQFP-64"}


def test_read_job_adds_the_description_package():
    rd = FakeReader()
    job = L.Run.read_job(rd, {"footprint": None}, ITEM, {}, "STM32G071RBT6", ["u"], "STM32G071RBT6", None)
    assert job["package"] == "STM32G071RBT6 (LQFP-64)"
    assert job["bom_package"] == "STM32G071RBT6"           # the cross-check's BOM package: never the description


def test_an_answer_saved_under_the_plain_hint_is_kept():
    rd = FakeReader(answered_hints={"STM32G071RBT6"})
    job = L.Run.read_job(rd, {"footprint": None}, ITEM, {}, "STM32G071RBT6", ["u"], "STM32G071RBT6", None)
    assert job["package"] == "STM32G071RBT6" and rd.asked == ["STM32G071RBT6"]


GENERIC = ("GENERIC PACKAGE VIEW\nImages above are just a representation of the package family.\n"
           "{a}\nPLASTIC QUAD FLATPACK - NO LEAD\n")


def test_ti_generic_view_of_another_package_is_not_this_ones():
    texts = ["MSP430FR2633IRHBR VQFN (RHB) 32 pins ordering information"] + ["Electrical characteristics"] * 8 + [
        GENERIC.format(a="RGE 24 VQFN - 1 mm max height"),
        "PACKAGE OUTLINE\nRGE0024H VQFN - 1 mm max height\nmm A B D E e b L min max",
        GENERIC.format(a="VQFN - 1 mm max heightRHB 32"),
        "PACKAGE OUTLINE\nRHB0032E VQFN - 1 mm max height\nmm A B D E e b L min max"]
    rows = DR.page_scores(texts, "MSP430FR2633IRHBR", "MSP430FR2633IRHBR (VQFN-32 (RHB))")[0]
    assert rows[9]["other"] and not rows[9]["own"]          # the RGE-24 view
    assert rows[11]["own"] and not rows[11]["other"]        # the RHB-32 view


@lite
def test_an_assistant_answer_saved_under_the_plain_hint_is_kept(tmp_path):
    rd = FakeReader()
    rd.assistant = tmp_path
    plain = {"key": "STM32G071RBT6", "package": "STM32G071RBT6", "part": "STM32G071RBT6"}
    d = DA.folder(tmp_path, plain)
    d.mkdir(parents=True)
    (d / "job.json").write_text(json.dumps({"key": "STM32G071RBT6", "part": "STM32G071RBT6"}))
    rd.job = lambda part, urls, hint, **kw: (rd.asked.append(hint), {"key": hint, "package": hint, "part": part})[1]
    job = L.Run.read_job(rd, {"footprint": None}, ITEM, {}, "STM32G071RBT6", ["u"], "STM32G071RBT6", None)
    assert job["package"] == "STM32G071RBT6 (LQFP-64)"      # asked, not answered yet: the description's words added
    (d / "answer.json").write_text("{}")
    rd.asked.clear()
    job = L.Run.read_job(rd, {"footprint": None}, ITEM, {}, "STM32G071RBT6", ["u"], "STM32G071RBT6", None)
    assert job["package"] == "STM32G071RBT6" and rd.asked == ["STM32G071RBT6"]   # your assistant's answer is kept


def test_the_description_words_are_never_evidence_a_check_trusts(monkeypatch=None):
    """Review 2026-12-01: the description's package words pick the pages, but datasheet.process gets only the BOM's
    footprint as its trusted `package` (a reverse-pinned exemption and the self-check read it), as before this change."""
    from ecadlib import datasheet as D
    seen = []

    def fake(ext, part, url, model, offset, msg, facts=None, tables=None, package=None):
        seen.append(package)
        raise D.DatasheetError("stop")
    old_p, old_m = D.process, D.parse_message
    D.process, D.parse_message = fake, (lambda m: {})
    try:
        rd = D.Reader.__new__(D.Reader)
        job = {"part": "X", "url": "u", "model": "m", "offset": 0, "package": "X (SOT-143R)", "bom_package": "X"}
        assert rd._judge(job, {"message": {}})[0] == "failed"
    finally:
        D.process, D.parse_message = old_p, old_m
    assert seen == ["X"], seen
