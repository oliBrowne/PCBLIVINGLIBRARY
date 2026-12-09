"""Page picking and the reads it asks for, round 2 (independent review of 2026-12-09). Each test is a general rule,
shown on the kind of datasheet or answer that exposed it, with the cases that must not change next to it. The page
texts are SYNTHETIC, laid out like the makers' pages, not copies.
    python3 -m tests.run_all test_pagepick_1209"""
import copy, json, tempfile
from pathlib import Path

from ecadlib import datasheet as D, ds_assistant as DA
from tests import test_datasheet as TD, test_datasheet_batch as TB, test_ds_route as TR
from tests.fixtures_lite import lite

URL, PART, HINT = "https://a/ldo.pdf", "TESTLDO-H33TRG1", "SOT-223-3_TabPin2"
ASSIST = {"datasheet": {"reader": "assistant"}}          # free reads, the default page budget (6)


# ---------------------------------------------------------------- a package name's pin count after its outline number
def test_a_family_word_glued_to_its_outline_number_still_gives_the_pin_count():
    # Infineon's PG-SOT223-4, Diodes' U-DFN2020-6, ADI's "14-Terminal LGA (CC-14-1)": the word before the count is the
    # family with its body or outline digits, so the count is the package's (round 1 dropped it: no self-check)
    for name, n in (("PG-SOT223-4", 4), ("PG-TO252-3", 3), ("PG-TO220-3", 3), ("U-DFN2020-6", 6),
                    ("X1-DFN1006-2", 2), ("X2-DFN0603-2", 2), ("W-DFN3020-8", 8), ("V-DFN3030-8", 8),
                    ("U-QFN3030-16", 16), ("14-Terminal LGA (CC-14-1)", 14), ("PG-TSDSON-8", 8),
                    ("PowerPAK-SO-8_Single", 8), ("SOIC-8_3.9x4.9mm_P1.27mm", 8)):
        assert D.name_facts(name)["count"] == n, (name, D.name_facts(name)["count"])
    e = copy.deepcopy(TD.GOOD)                       # and a read that says another pin count is still caught
    e["package"]["name"] = "U-DFN2020-6"
    assert any("says 6 pins" in r for r in D.process(e, "TESTPART", "u")["needs_review"])


def test_a_product_or_series_number_after_words_that_are_no_package_is_still_no_pin_count():
    for name in ("ESP32-C3-MINI-1_13.2x16.6mm", "ESP32-WROOM-32", "ESP32-S3-WROOM-1", "ESP-WROOM-02", "WE-PD-1050",
                 "IHLP-1616BZ-11", "Crystal-SMD-3225-4", "BAT54-E3-08", "AP7361C-33E-13", "MF-MSMF050-2",
                 "NX3225GA-16.000M-STD-CRG-2", "XPEBWT-L1-0000-00E51", "IND-2.2UH-VLS3015CX-2R2M-1", "LB Q39G-L2N2-35-1",
                 "MLX90614ESF-BAA-000-TU", "ECS-2520MV-250-BN-TR"):
        assert D.name_facts(name)["count"] is None, (name, D.name_facts(name)["count"])



# ---------------------------------------------------------------- a wider read's answer that is the narrower one again
def _run(d, data, rules=ASSIST):
    """One run in reader = "assistant" mode -> (result, None), or (None, the request folder the part waits on)."""
    rd = TR.reader(d, {URL: data}, rules=rules)
    try:
        return rd.read_now(rd.job(PART, [(URL, "BOM")], HINT)), None
    except D.AssistantPending as e:
        return None, DA.root(Path(d) / "out") / e.rid


def _answer(f, ext, indent=None):
    (f / "answer.json").write_text(json.dumps(ext, indent=indent), encoding="utf-8")


def test_the_same_answer_to_a_wider_read_citing_the_same_datasheet_pages_is_taken():
    """A 30-page PDF read from 5 pages (1, 2, 11, 13, 19), then whole. The first answer leaves the body length out and
    cites page 1, which is datasheet page 1 in both reads: the whole PDF's honest answer can be the same JSON (the
    length is printed nowhere). Round 1 set it aside and asked again on every run, so the part never settled; it is
    taken now and the part is held on it, as before round 1."""
    data = TR.pdf_lines(TR.ldo_pages(30))
    with tempfile.TemporaryDirectory() as d:
        _, f0 = _run(d, data)
        _answer(f0, TR.INCOMPLETE)
        _, f1 = _run(d, data)
        assert f1 is not None and f1 != f0, (f0, f1)
        _answer(f1, TR.INCOMPLETE, indent=2)
        res, again = _run(d, data)
        assert again is None and (f1 / "answer.json").is_file() and not list(f1.glob("answer.copied*")), again
        route = res["sidecar"]["route"]
        assert [a["verdict"] for a in route["attempts"]] == ["incomplete", "incomplete"], route
        assert [a["pages"] for a in route["attempts"]] == [5, "all"], route
        assert any("body_length" in r for r in res["needs_review"]), res["needs_review"]   # held on its gap


def test_the_earlier_answer_citing_the_earlier_reads_page_numbers_is_asked_again():
    """W25Q64JVSSIQ and LCMXO2-1200HC (2026-12-06): the wider read's answer.json was the narrower read's word for word,
    its citations the narrower sent.pdf's numbers (LCMXO2: 19/20/21 = datasheet 92/97/98 there, 50/90/91 in the wider
    read). Page 4 of the 5 pages sent is datasheet page 13 (the drawing); page 4 of the whole PDF is not."""
    data = TR.pdf_lines(TR.ldo_pages(30))
    lazy = TR.on_page(TR.INCOMPLETE, 4)
    with tempfile.TemporaryDirectory() as d:
        _, f0 = _run(d, data)
        _answer(f0, lazy)
        _, f1 = _run(d, data)
        _answer(f1, lazy, indent=3)
        res, again = _run(d, data)
        assert res is None and again == f1, (res, again)
        assert not (f1 / "answer.json").exists() and (f1 / DA.COPIED).is_file()
        assert f1.name in DA.waiting(DA.root(Path(d) / "out"))
        _answer(f1, TR.on_page(TR.GOOD, 13))                     # read afresh: the drawing is page 13 of the whole PDF
        res, again = _run(d, data)
        assert again is None and [a["verdict"] for a in res["sidecar"]["route"]["attempts"]] == ["incomplete", "ok"]


def test_a_wider_read_that_changed_nothing_is_not_widened_again():
    """The same answer taken again meets the rule of #372: the read before fell short the same way, so the route stops
    and holds the part on it, saying why (round 1's set-aside hid it from that rule). Page budget 3: pages 1, 13 and
    19, then 1, 2, 11, 13 and 19, then the whole PDF; the pin assignment on page 1, which both reads number 1."""
    pages = TR.ldo_pages(30)
    pages[0] = ["TESTLDO 1A low dropout regulator", "Pin Assignment", "(Top View)", "SOT223: 1 ADJ/GND 2 VOUT 3 VIN"]
    data = TR.pdf_lines(pages)
    rules = {"datasheet": {"reader": "assistant", "page_budget": 3}}
    with tempfile.TemporaryDirectory() as d:
        _, f0 = _run(d, data, rules)
        _answer(f0, TR.INCOMPLETE)
        _, f1 = _run(d, data, rules)
        _answer(f1, TR.INCOMPLETE)
        res, again = _run(d, data, rules)
        assert again is None, again
        route = res["sidecar"]["route"]
        assert [a["pages"] for a in route["attempts"]] == [3, 5], route
        assert "fell short the same way" in route["stopped"]["why"], route


@lite
def test_a_copy_that_cannot_take_the_usual_name_is_set_aside_under_another(tmp_path, monkeypatch):
    """answer.copied.json open in a program that locks it (Windows) or not a file: answer.json was left in place, the
    read listed nowhere as waiting, and the part said it waited (review 2026-12-09)."""
    data = TR.pdf_lines(TR.ldo_pages(30))
    lazy = TR.on_page(TR.INCOMPLETE, 4)
    d = str(tmp_path)
    _, f0 = _run(d, data)
    _answer(f0, lazy)
    _, f1 = _run(d, data)
    _answer(f1, lazy)
    (f1 / DA.COPIED).mkdir()                                     # cannot be replaced
    res, again = _run(d, data)
    assert res is None and again == f1 and not (f1 / "answer.json").exists(), (res, again)
    assert (f1 / "answer.copied.2.json").is_file() and f1.name in DA.waiting(DA.root(tmp_path / "out"))


@lite
def test_a_copy_that_cannot_be_moved_at_all_stops_the_read_naming_the_file(tmp_path, monkeypatch):
    data = TR.pdf_lines(TR.ldo_pages(30))
    lazy = TR.on_page(TR.INCOMPLETE, 4)
    d = str(tmp_path)
    _, f0 = _run(d, data)
    _answer(f0, lazy)
    _, f1 = _run(d, data)
    _answer(f1, lazy)
    real = Path.replace

    def locked(self, target):                                    # a read-only folder: nothing in it can be renamed
        if Path(target).name.startswith("answer.copied"):
            raise PermissionError(13, "Permission denied", str(target))
        return real(self, target)
    monkeypatch.setattr(Path, "replace", locked)
    rd = TR.reader(d, {URL: data}, rules=ASSIST)
    try:
        rd.read_now(rd.job(PART, [(URL, "BOM")], HINT))
    except D.AssistantPending as e:
        raise AssertionError(f"said to wait on a read that is listed nowhere: {e}")
    except D.DatasheetError as e:
        msg = str(e)
        assert f1.name in msg and "answer.json" in msg and "delete it" in msg and "; " not in msg, msg
    else:
        raise AssertionError("the copied answer was taken")
    assert (f1 / "answer.json").is_file()                        # nothing lost: the person deletes it


def test_the_more_pages_section_is_written_only_for_a_read_of_other_pages():
    """request.md's "A read of more pages" was written for a ladder step on the same pages too (another model, the
    same 5 pages), and said the earlier read "left something out" after a misread value as well."""
    data = TR.pdf_lines(TR.ldo_pages(30))
    with tempfile.TemporaryDirectory() as d:
        _, f0 = _run(d, data)
        _answer(f0, TR.on_page(TR.INCOMPLETE, 4))
        _, f1 = _run(d, data)
        md = (f1 / "request.md").read_text(encoding="utf-8")
        assert "## A read of more pages" in md and "page number in this sent.pdf" in md, md
        assert "fell short of ecadlib's checks" in md and "left something out" not in md, md
        base = DA.root(Path(d) / "out")
        job = json.loads((f1 / "job.json").read_text(encoding="utf-8"))
        five = {"part": PART, "key": "k-ladder-same-pages", "earlier_keys": [job["key"]], "offset": [1, 2, 11, 13, 19],
                "level": 0, "data": data, "route": {"attempts": [{"pages": 5, "verdict": "failed", "why": ["x"]}]}}
        md = (DA.request(base, five) / "request.md").read_text(encoding="utf-8")
        assert "## A read of more pages" not in md, md



# ---------------------------------------------------------------- the whole PDF after its cut: only where it is free
def test_a_paid_read_of_a_41_to_60_page_pdf_is_not_sent_whole_after_its_cut():
    """[datasheet] page_budget 60 over auto_pages 40, paid API: round 1 sent a 41-60 page PDF whole after a cut that
    left something out (or failed a check), and then the feedback turn on the whole PDF: a part's worst case went
    from $4.10 to $7.35 (review 2026-12-09), and when the cost cap refused that step the cut's paid-for answer was
    lost. A paid read keeps the cut as its only step, as before round 1: the estimate, the cap and the requests."""
    data = TR.pdf_lines(TR.ldo_pages(50))
    cut = D.prepare(data, None, 40, D.MAX_PAGES)[1]
    for answer in (TR.INCOMPLETE, TR.BAD):
        api = TR.ModelAPI(lambda m, n, a=answer: a)
        with tempfile.TemporaryDirectory() as d, TB.patched(api):
            rd = TR.reader(d, {URL: data}, rules={"datasheet": {"page_budget": 60}})
            rd.count_tokens = False
            j = rd.job(PART, [(URL, "BOM")], HINT)
            assert j["levels"] == [None] and j["offset"] == cut, (j["levels"], j["offset"])
            est = rd.estimate([j])["rows"][0]
            assert est["usd_max_route"] == est["usd_max"], est            # one request is all it can cost
            res = rd.read_now(j)
            assert api.sent and all(n == len(cut) for _, n in api.sent), api.sent   # never the 50 pages
            assert [a["pages"] for a in res["sidecar"]["route"]["attempts"]] == [len(cut)], res["sidecar"]["route"]


def test_a_free_read_of_a_41_to_60_page_pdf_is_still_read_whole_after_its_cut():
    data = TR.pdf_lines(TR.ldo_pages(50))
    with tempfile.TemporaryDirectory() as d:
        rules = {"datasheet": {"reader": "assistant", "page_budget": 60}}
        _, f0 = _run(d, data, rules)
        assert json.loads((f0 / "job.json").read_text(encoding="utf-8"))["n_pages"] == 50
        _answer(f0, TR.INCOMPLETE)
        _, f1 = _run(d, data, rules)
        assert f1 is not None and f1 != f0 and D.pdf_pages((f1 / "sent.pdf").read_bytes()) == 50, f1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
