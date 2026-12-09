"""Which pages go to the datasheet reader: the misses of the 1000-part read review (2026-12-06/07). Each test is a
general rule, shown on the kind of datasheet that exposed it, with the cases that must not change next to it. The
page texts are SYNTHETIC, laid out like the makers' pages, not copies.
    python3 -m tests.test_pagepick_1207"""
import copy, json, tempfile
from pathlib import Path

from ecadlib import datasheet as D, ds_assistant as DA, ds_route as R
from tests import test_datasheet as TD, test_datasheet_batch as TB, test_ds_route as TR

FILL = "Electrical characteristics VDD supply current typical conditions"
URL, PART, HINT = "https://a/ldo.pdf", "TESTLDO-H33TRG1", "SOT-223-3_TabPin2"
WIDE = {"datasheet": {"page_budget": 60}}             # a page budget over [datasheet] auto_pages (40)


def _pages(n, **at):
    t = [FILL] * n
    for k, v in at.items():
        t[int(k[1:])] = v
    return t


# ---------------------------------------------------------------- pin pages under Microchip's headings
def _mcu():
    """SYNTHETIC 14/20-pin MCU datasheet: the pinout is "Pin Diagrams" (p6) and "Pin Allocation Tables" (p8); a
    chapter on the port registers is titled "Pin Configuration" (p41)."""
    return _pages(80, p0="TESTMCU18446 14/20-Pin Full-Featured Low Pin Count Microcontrollers",
                  p5="Pin Diagrams\n20-pin SSOP\nVDD 1 20 VSS\nRA5 2 19 RA0\nRA4 3 18 RA1\nMCLR/RA3 4 17 RA2",
                  p7="Pin Allocation Tables\nTABLE 3: 20-PIN ALLOCATION TABLE\nI/O 20-Pin SSOP ADC Reference Comparator\n"
                     "RA0 19 ANA0 DAC1OUT1 C1IN0+\nRA1 18 ANA1 VREF+ C1IN0-",
                  p40="15.2 Individual Pin Configuration\nThe IOCAPx and IOCANx registers enable the edge detectors",
                  p70="Package Outline 20-Lead Plastic Shrink Small Outline (SS) 5.30 mm Body [SSOP]\n"
                      "Units MILLIMETERS Dimension Limits MIN NOM MAX\nA1 0.05 - -\nE1 5.00 5.30 5.60\nD 6.90 7.20 7.50")


def test_pin_diagram_and_pin_allocation_table_pages_are_pin_pages():
    # PIC16F18446-I/SS (708 pages): pages 6-9 were never sent; the "pinout" page was the port chapter's p221
    texts = _mcu()
    rows = R.page_scores(texts, "TESTMCU18446-I/SS", "TESTMCU18446-I/SS")[0]
    assert rows[5]["pinout"] > 0 and rows[7]["pinout"] > 0, (rows[5], rows[7])
    pages, why = R.pick_pages(texts, 6, "TESTMCU18446-I/SS", "TESTMCU18446-I/SS")
    assert {6, 8, 71} <= set(pages), (pages, why)
    for words in ("Pin List (Alphabetical)", "TABLE 3-1: 36-QFN PIN LIST", "FIGURE 3-3: PIN DIAGRAM", "Pin Layout"):
        assert R.page_scores(_pages(5, p2=words), "X", None)[0][2]["pinout"] > 0, words     # USB2514B p9-11


def test_the_wider_pin_words_do_not_make_a_revision_or_contents_page_a_pin_page():
    # a revision history or a table of contents that uses the words keeps a noise page's score (a quarter), as with
    # "pin configuration" before: far under the pin pages', and never the page sent as the pinout
    texts = _mcu()
    texts[78] = "Revision History\nRevision B: updated the pin diagram and the pin list of the 20-pin package"
    texts[2] = "Table of Contents\n" + "\n".join(f"{w} .......... {i}" for i, w in enumerate(
        ["Pin Diagrams", "Pin Allocation Tables", "Device Overview", "Memory", "I/O Ports", "Packaging"], 4))
    rows = R.page_scores(texts, "TESTMCU18446-I/SS", "TESTMCU18446-I/SS")[0]
    assert rows[78]["noise"] and rows[2]["toc"] and rows[78]["pinout"] <= 1 and rows[2]["pinout"] <= 1, (rows[78], rows[2])
    assert min(rows[5]["pinout"], rows[7]["pinout"]) >= 3
    pages, why = R.pick_pages(texts, 6, "TESTMCU18446-I/SS", "TESTMCU18446-I/SS")
    assert {6, 8} <= set(pages) and not any("pinout" in why.get(p, []) for p in (3, 79)), (pages, why)
    assert R.page_scores(_pages(5, p2="Each pin has a diode to VDD"), "X", None)[0][2]["pinout"] == 0   # prose


# ---------------------------------------------------------------- a body width in mil is not a pin count
def test_a_body_width_in_mil_or_mm_is_not_a_pin_count():
    # W25Q64JV p67 "10.1 8-Pin SOIC 208-mil (Package Code SS)" read as SO208: another package's drawing
    assert R.package_tokens("10.1 8-Pin SOIC 208-mil (Package Code SS)") == {"SO8"}
    assert R.package_tokens("16-pin SOIC 300mil") == {"SO16"} == R.package_tokens("10.3 16-Pin SOIC 300-mil")
    assert R.package_tokens("8-pin SOIC 150-mil") == {"SO8"} == R.package_tokens("8-pin SOIC 150 mils")
    assert R.package_tokens("SOIC 208mil") == {"SO"} == R.package_tokens("SOP 150 mil")      # no count: the family
    assert R.package_tokens("QFN 4mm x 4mm") == {"QFN"} and R.package_tokens("TSSOP 4.4mm") == {"TSSOP"}
    # what was a pin count still is
    assert R.package_tokens("SOIC 8") == {"SO8"} and R.package_tokens("TSSOP 20") == {"TSSOP20"}
    assert R.package_tokens("SOIC-16 WB") == {"SO16"} and R.package_tokens("LQFP-100") == {"QFP100"}
    assert R.package_tokens("SOIC 8 MIL-STD-883 screened") == {"SO8"}                         # not a width
    assert R.package_tokens("QFN 3x3") == {"QFN"} and R.package_tokens("WSON 6x5-mm") == {"SON"}   # as before


def _flash():
    """SYNTHETIC serial flash datasheet, three packages: the ordering key names them by pin count and body width."""
    dims = "Symbol Millimeters Inches\nMin Nom Max Min Nom Max\nA 1.75 1.95 2.16\nA1 0.05 0.15 0.25\nb 0.35 0.42 0.48\n" \
           "D 5.18 5.28 5.38\nE1 5.13 5.23 5.33\ne 1.27 BSC"
    return _pages(70, p0="TESTFLASH64 3V 64M-BIT SERIAL FLASH MEMORY",
                  p5="Pin Configuration SOIC 208-mil\nFigure 1a. Pin Assignments, 8-pin SOIC 208-mil (Package Code SS)\n"
                     "PIN NO. PIN NAME I/O FUNCTION\n1 /CS I Chip Select Input\n2 DO (IO1) I/O Data Output",
                  p59="10.1 8-Pin SOIC 208-mil (Package Code SS)\n" + dims,
                  p60="10.2 8-Pad WSON 6x5-mm (Package Code ZP)\n" + dims,
                  p61="10.3 16-Pin SOIC 300-mil (Package Code SF)\n" + dims,
                  p65="11. ORDERING INFORMATION\nValid part numbers: TESTFLASH64SSIQ TESTFLASH64SFIQ TESTFLASH64ZPIQ\n"
                      "TESTFLASH64 xx I Q\nSS = 8-pin SOIC 208-mil  SF = 16-pin SOIC 300-mil  ZP = 8-pad WSON 6x5-mm")


def test_the_parts_own_drawing_titled_with_a_mil_width_is_sent():
    texts = _flash()
    rows, own, _, _ = R.page_scores(texts, "TESTFLASH64SSIQ", "TESTFLASH64SSIQ")
    assert own == {"SO8"}, own
    assert rows[59]["own"] and not rows[59]["other"], rows[59]
    pages, why = R.pick_pages(texts, 6, "TESTFLASH64SSIQ", "TESTFLASH64SSIQ")
    assert 60 in pages and "drawing" in why[60], (pages, why)
    # the other packages' drawings stay another package's: the 16-pin SOIC and the WSON are not sent in its place
    assert rows[61]["other"] and rows[60]["other"] and not {61, 62} & set(pages), (rows[60], rows[61], pages)
    rows16, own16, _, _ = R.page_scores(texts, "TESTFLASH64SFIQ", "TESTFLASH64SFIQ")
    assert own16 == {"SO16"} and rows16[61]["own"] and rows16[59]["other"], (own16, rows16[59], rows16[61])


def test_a_page_of_the_same_family_at_another_body_width_is_another_packages():
    """Once the width is no pin count, "SOIC 300-mil" alone names only the family: it would match an 8-pin SOIC. The
    part's ordering key prints its width (SS = 8-pin SOIC 208-mil), so a page that names the family at another width
    only stays another package's (W25Q64JV p7, the 16-pin part's pin page; W25Q16JV's two 8-pin SOIC drawings)."""
    assert R.body_mils("8-Pin SOIC 208-mil") == {"SO": {208}} == R.body_mils("SOP 208mil")
    assert R.body_mils("SOIC 150 mils, TSSOP 173-mil") == {"SO": {150}, "TSSOP": {173}}
    assert R.body_mils("SOIC-8, 100 mil pitch, MIL-STD-883") == {}
    texts = _flash()
    texts[6] = "3.4 Pin Configuration SOIC 300-mil\n3.5 Pin Description SOIC 300-mil\nPIN NO. PIN NAME I/O FUNCTION\n" \
               "1 /HOLD (IO3) I/O Hold Input\n2 VCC Power Supply"
    texts[62] = texts[59].replace("10.1 8-Pin SOIC 208-mil (Package Code SS)", "10.4 8-Pin SOIC 150-mil (Package Code SN)")
    texts[65] = "11. ORDERING INFORMATION\nValid part numbers: TESTFLASH64SSIQ TESTFLASH64SFIQ TESTFLASH64ZPIQ " \
                "TESTFLASH64SNIQ\nTESTFLASH64 xx I Q\nSS = 8-pin SOIC 208-mil  SF = 16-pin SOIC 300-mil  " \
                "ZP = 8-pad WSON 6x5-mm  SN = 8-pin SOIC 150-mil"
    rows, own, _, _ = R.page_scores(texts, "TESTFLASH64SSIQ", "TESTFLASH64SSIQ")
    assert own == {"SO8"} and rows[5]["own"] and rows[59]["own"], (own, rows[5], rows[59])
    assert rows[6]["other"] and rows[62]["other"] and not rows[6]["own"] and not rows[62]["own"], (rows[6], rows[62])
    pages, why = R.pick_pages(texts, 6, "TESTFLASH64SSIQ", "TESTFLASH64SSIQ")
    assert {6, 60} <= set(pages) and not {7, 63} & set(pages), (pages, why)
    assert "pinout" in why[6] and "drawing" in why[60], why
    # the 150-mil part of the same family: its own drawing, not the 208-mil one
    rows, own, _, _ = R.page_scores(texts, "TESTFLASH64SNIQ", "TESTFLASH64SNIQ")
    assert own == {"SO8"} and rows[62]["own"] and rows[59]["other"], (own, rows[59], rows[62])
    pages, why = R.pick_pages(texts, 6, "TESTFLASH64SNIQ", "TESTFLASH64SNIQ")
    assert 63 in pages and 60 not in pages and "drawing" in why[63], (pages, why)
    # the 16-pin part: the 300-mil pages are its own
    rows, own, _, _ = R.page_scores(texts, "TESTFLASH64SFIQ", "TESTFLASH64SFIQ")
    assert own == {"SO16"} and rows[6]["own"] and rows[61]["own"] and rows[5]["other"], (own, rows[5], rows[6], rows[61])
    # a part whose width is not known (no ordering key): a page naming the family and a width is not ruled out by it
    rows, own, _, _ = R.page_scores(_pages(8, p3="Package outline SOIC 150-mil\nA1 0.10 0.25 mm Min Max"), "X", "SOIC-8")
    assert own == {"SO8"} and rows[3]["own"], (own, rows[3])


def test_an_ordering_key_entry_with_a_mil_width_gives_the_family_not_a_pin_count():
    texts = ["Order code: TESTFL32SA TESTFL32SB TESTFL32WA\nPackage: S = SOIC 208mil  W = WSON 6x5mm\nA = industrial B = extended"]
    toks, why, _ = R.ordering_key(texts, "TESTFL32SA")
    assert toks == {"SO"} or toks == set(), (toks, why)          # never SO208
    toks, _, _ = R.ordering_key(["Order code: TESTFL32SA TESTFL32WA\nPackage: S = SOIC 8  W = WSON 8"], "TESTFL32SA")
    assert toks == {"SO8"}, toks                                 # a count printed after the family still is one


# ---------------------------------------------------------------- a drawing page that is only a picture and a title
HEAD = "TESTFLASH128\nTest Silicon Inc. - www.example.com {}\nRev. A1\n"


def _picture_pages(**at):
    """SYNTHETIC flash datasheet whose package drawings are pictures: each drawing page's text is the running header
    and the section title."""
    t = [HEAD.format(i + 1) + FILL for i in range(80)]
    at = {"p74": "11. ORDERING INFORMATION - Valid Part Numbers\nTESTFLASH128-JBLE TESTFLASH128-JMLE TESTFLASH128-JGLE\n"
                 "B = 8-pin SOIC 208mil\nM = 16-pin SOIC 300mil\nG = 24-ball TFBGA 6x8mm", **at}
    for k, v in at.items():
        t[int(k[1:])] = HEAD.format(int(k[1:]) + 1) + v
    return t


def test_a_picture_page_titled_with_this_packages_family_and_pin_count_is_its_drawing():
    # IS25LP128F-JBLE p176: "10.5 8-PIN JEDEC 208MIL BROAD SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE (B)" over a
    # picture; scored drawing 0, so no request sent the part's only drawing
    texts = _picture_pages(p67="10.2 16-LEAD PLASTIC SMALL OUTLINE PACKAGE (300 MILS BODY WIDTH) (M)",
                           p68="10.3 24-BALL THIN PROFILE FINE PITCH BGA 6X8MM 4X6 BALL ARRAY (G)",
                           p69="10.5 8-PIN JEDEC 208MIL BROAD SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE (B)")
    rows, own, _, _ = R.page_scores(texts, "TESTFLASH128-JBLE", "TESTFLASH128-JBLE")
    assert own == {"SO8"}, own
    assert rows[69]["drawing"] >= 5, rows[69]
    pages, why = R.pick_pages(texts, 6, "TESTFLASH128-JBLE", "TESTFLASH128-JBLE")
    assert 70 in pages and "drawing" in why[70], (pages, why)
    assert rows[67]["drawing"] == 0 and rows[68]["drawing"] == 0 and not {68, 69} & set(pages), (rows[67], rows[68], pages)


def test_a_picture_page_of_another_pin_count_or_with_no_count_stays_no_drawing():
    other = _picture_pages(p69="10.5 14-PIN SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE (D)")   # this family, 14 pins
    assert R.page_scores(other, "TESTFLASH128-JBLE", "TESTFLASH128-JBLE")[0][69]["drawing"] == 0
    both = _picture_pages(p69="10.5 8-PIN AND 16-PIN SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE")   # two counts
    assert R.page_scores(both, "TESTFLASH128-JBLE", "TESTFLASH128-JBLE")[0][69]["drawing"] == 0
    bare = _picture_pages(p69="SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE")                    # no count at all
    assert R.page_scores(bare, "TESTFLASH128-JBLE", "TESTFLASH128-JBLE")[0][69]["drawing"] == 0
    prose = _picture_pages(p69="The 8-pin SOIC package is shipped in tubes of 95 parts or on reels of 2000 parts; "
                               "moisture sensitivity level 1 per the JEDEC standard, peak reflow at 260 C")
    assert R.page_scores(prose, "TESTFLASH128-JBLE", "TESTFLASH128-JBLE")[0][69]["drawing"] == 0   # a text page
    reel = _picture_pages(p69="8-PIN SOIC PACKAGE TAPE AND REEL")                                   # not the outline
    assert R.page_scores(reel, "TESTFLASH128-JBLE", "TESTFLASH128-JBLE")[0][69]["drawing"] == 0
    # as before: a short page naming only a family is not taken for a drawing
    assert R.page_scores(_pages(5, p2="LQFP Package"), "X", "LQFP-48")[0][2]["drawing"] == 0


# ---------------------------------------------------------------- a 41-60 page PDF under a 60-page budget
def _reader(d, data, rules=WIDE):
    return TR.reader(d, {URL: data}, rules=rules)


def test_a_pdf_within_the_page_budget_is_read_whole_after_its_cut_left_something_out():
    """page_budget 60 over auto_pages 40: a 50-page PDF was cut to the pages the keyword picker finds and never read
    whole, whatever the answer left out (USB2514B's pin pages, ESP32-C3-MINI-1's drawing, L7805's order code). Free
    reads only (reader = "assistant"): a paid read keeps the cut alone (review 2026-12-09, test_pagepick_1209)."""
    data = TR.pdf_lines(TR.ldo_pages(50))
    old_cut = D.prepare(data, None, 40, D.MAX_PAGES)[1]
    assert isinstance(old_cut, list) and len(old_cut) < 50, old_cut
    with tempfile.TemporaryDirectory() as d:
        rd = _reader(d, data, ASSIST)
        j = rd.job(PART, [(URL, "BOM")], HINT)
        # the first request is the one of before: the same pages, the same key (a saved answer still answers it)
        assert j["offset"] == old_cut, (j["offset"], old_cut)
        assert j["key"] == D.ResultCache.key(j["src_hash"], j["model"], PART, HINT, old_cut, rd.effort), j["key"]
        _, f0 = _run(d, data)
        (f0 / "answer.json").write_text(json.dumps(TR.INCOMPLETE), encoding="utf-8")
        _, f1 = _run(d, data)
        assert D.pdf_pages((f1 / "sent.pdf").read_bytes()) == 50, f1
        (f1 / "answer.json").write_text(json.dumps(TR.GOOD), encoding="utf-8")
        res, again = _run(d, data)
        assert again is None, again
        assert [a["verdict"] for a in res["sidecar"]["route"]["attempts"]] == ["incomplete", "ok"]
        assert [a["pages"] for a in res["sidecar"]["route"]["attempts"]] == [len(old_cut), "all"]
        assert res["needs_review"] == [], res["needs_review"]      # read whole: no "only some pages were sent"


def test_a_cut_that_reads_right_is_kept_and_nothing_more_is_asked():
    data = TR.pdf_lines(TR.ldo_pages(50))
    api = TR.ModelAPI(lambda m, n: TR.GOOD)
    with tempfile.TemporaryDirectory() as d, TB.patched(api):
        rd = _reader(d, data)
        res = rd.read_now(rd.job(PART, [(URL, "BOM")], HINT))
        assert len(api.sent) == 1 and api.sent[0][1] < 50, api.sent
        assert [a["verdict"] for a in res["sidecar"]["route"]["attempts"]] == ["ok"]


def test_the_whole_pdf_step_is_only_for_a_cut_pdf_within_the_page_budget():
    free = lambda **k: {"datasheet": {"reader": "assistant", **k}}   # (the mode the step is taken in)
    with tempfile.TemporaryDirectory() as d:
        # 30 pages: sent whole the first time, nothing wider to ask
        small = TR.pdf_lines(TR.ldo_pages(30))
        j = _reader(d, small, free(page_budget=60)).job(PART, [(URL, "BOM")], HINT)
        assert j["levels"] == [None] and j["offset"] == 0, (j["levels"], j["offset"])
    with tempfile.TemporaryDirectory() as d:
        # 50 pages, no page budget ([datasheet] page_budget = 0): the cut of before, and no second step
        data = TR.pdf_lines(TR.ldo_pages(50))
        j = _reader(d, data, free(page_budget=0)).job(PART, [(URL, "BOM")], HINT)
        assert j["levels"] == [None] and isinstance(j["offset"], list), j["levels"]
        # the default budget (6): picked pages, wider picks, then one cut of the whole PDF, as before
        j = _reader(d, data, free()).job(PART, [(URL, "BOM")], HINT)
        assert j["levels"][-1] is None and j["levels"].count(None) == 1 and isinstance(j["levels"][0], list), j["levels"]
        # the 60-page budget: the cut, then the whole PDF
        assert _reader(d, data, free(page_budget=60)).job(PART, [(URL, "BOM")], HINT)["levels"] == [None, None]
    with tempfile.TemporaryDirectory() as d:
        # 70 pages under the 60-page budget: page picking as before (one whole-PDF step at the end)
        big = TR.pdf_lines(TR.ldo_pages(70))
        j = _reader(d, big, free(page_budget=60)).job(PART, [(URL, "BOM")], HINT)
        assert j["levels"].count(None) == 1 and j["levels"][-1] is None, j["levels"]
    with tempfile.TemporaryDirectory() as d:
        # 50 pages with no text layer: nothing to pick by, so the first request was the whole PDF already
        blank = TR.pdf_lines([[] for _ in range(50)])
        j = _reader(d, blank, free(page_budget=60)).job(PART, [(URL, "BOM")], HINT)
        assert j["levels"] == [None] and j["offset"] == 0, (j["levels"], j["offset"])


# ---------------------------------------------------------------- a wider read answered with the narrower read's answer
ASSIST = {"datasheet": {"reader": "assistant", "page_budget": 60}}


def _run(d, data, rules=ASSIST):
    """One run in reader = "assistant" mode -> (result, None), or (None, the request folder the part waits on)."""
    rd = _reader(d, data, rules)
    try:
        return rd.read_now(rd.job(PART, [(URL, "BOM")], HINT)), None
    except D.AssistantPending as e:
        (f,) = [p for p in DA.root(Path(d) / "out").iterdir() if p.is_dir() and p.name == e.rid]   # the read's id
        return None, f


def test_a_wider_read_answered_with_a_copy_of_the_narrower_answer_is_asked_again():
    """W25Q64JVSSIQ (2026-12-06): the 28-page re-read's answer.json was the 6-page answer word for word ("The attached
    PDF (6 pages ..."), so the pages added for it were never read and the part was held on the first read's gaps.
    The copy cites the drawing as page 11 of the 13-page cut (datasheet page 13), which is another page in the whole
    PDF (review 2026-12-09: the same answer citing the same datasheet pages may be honest, and is taken)."""
    data = TR.pdf_lines(TR.ldo_pages(50))
    lazy = TR.on_page(TR.INCOMPLETE, 11)
    with tempfile.TemporaryDirectory() as d:
        _, f0 = _run(d, data)
        (f0 / "answer.json").write_text(json.dumps(lazy), encoding="utf-8")
        _, f1 = _run(d, data)                                    # incomplete: the whole PDF is asked for
        assert f1 is not None and f1 != f0, (f0, f1)
        (f1 / "answer.json").write_text(json.dumps(lazy, indent=2), encoding="utf-8")   # the same answer
        res, again = _run(d, data)
        assert res is None and again == f1, (res, again)         # not taken: still waiting, on the same folder
        assert not (f1 / "answer.json").exists() and (f1 / "answer.copied.json").is_file()
        assert f1.name in DA.waiting(DA.root(Path(d) / "out"))
        res, again = _run(d, data)                               # and it stays so
        assert res is None and again == f1
        (f1 / "answer.json").write_text(json.dumps(TR.on_page(TR.GOOD, 13)), encoding="utf-8")   # read afresh
        res, again = _run(d, data)
        assert again is None and [a["verdict"] for a in res["sidecar"]["route"]["attempts"]] == ["incomplete", "ok"]


def test_a_wider_read_with_an_answer_of_its_own_is_taken_even_when_it_is_still_incomplete():
    data = TR.pdf_lines(TR.ldo_pages(50))
    fresh = copy.deepcopy(TR.INCOMPLETE)
    fresh["notes"] = ["read again from all 50 pages: the body length is not printed"]
    with tempfile.TemporaryDirectory() as d:
        _, f0 = _run(d, data)
        (f0 / "answer.json").write_text(json.dumps(TR.INCOMPLETE), encoding="utf-8")
        _, f1 = _run(d, data)
        (f1 / "answer.json").write_text(json.dumps(fresh), encoding="utf-8")
        res, again = _run(d, data)
        assert again is None and (f1 / "answer.json").is_file() and not (f1 / "answer.copied.json").exists()
        assert [a["verdict"] for a in res["sidecar"]["route"]["attempts"]] == ["incomplete", "incomplete"]
        assert any("body_length" in r for r in res["needs_review"]), res["needs_review"]   # held on its own gaps


def test_a_first_read_is_never_taken_for_a_copy():
    data = TR.pdf_lines(TR.ldo_pages(30))
    with tempfile.TemporaryDirectory() as d:
        _, f0 = _run(d, data)
        (f0 / "answer.json").write_text(json.dumps(TR.GOOD), encoding="utf-8")
        res, again = _run(d, data)
        assert again is None and res["needs_review"] == [] and (f0 / "answer.json").is_file()


# ---------------------------------------------------------------- a product name's number is not a pin count
def test_a_number_after_a_product_word_is_not_a_pin_count():
    # ESP32-C3-MINI-1-N4: the read named the module's land "ESP32-C3-MINI-1_13.2x16.6mm" and the self-check said
    # "name ... says 1 pins, pin_count is 53"
    for name in ("ESP32-C3-MINI-1_13.2x16.6mm", "ESP32-WROOM-32", "ESP32-S3-WROOM-1", "ESP-WROOM-02", "WE-PD-1050"):
        assert D.name_facts(name)["count"] is None, name
    e = copy.deepcopy(TD.GOOD)
    e["package"]["name"] = "ESP32-C3-MINI-1_5x5mm"
    assert not [r for r in D.process(e, "TESTPART", "u")["needs_review"] if "pins, pin_count is" in r]


def test_a_package_names_pin_count_is_still_read_and_still_checked():
    for name, n in (("SOIC-8_3.9x4.9mm_P1.27mm", 8), ("TSSOP-14_4.4x5mm_P0.65mm", 14), ("HTSSOP-20-1EP_4.4x6.5mm_P0.65mm", 20),
                    ("VQFN-20-1EP_3x3mm_P0.5mm_EP1.45x1.45mm", 20), ("SOT-23-5", 5), ("TSOT-23-6_MK06A", 6), ("TO-252-2", 2),
                    ("PowerPAK-SO-8_Single", 8), ("PG-TSDSON-8_3.3x3.3mm", 8), ("LFCSP-WQ-16-1EP_3x3mm", 16),
                    ("PowerDI3333-8", 8), ("CP-16-23", 16), ("LGA-14_3x2.5mm_P0.5mm", 14)):
        assert D.name_facts(name)["count"] == n, (name, D.name_facts(name)["count"])
    assert D.name_facts("SOT-23")["count"] is None and D.name_facts("SOT-23-⑤")["count"] is None
    e = copy.deepcopy(TD.GOOD)                       # a package name that disagrees with the pin count is still held
    e["package"]["name"] = "VQFN-20-1EP_3x3mm_P0.5mm_EP1.45x1.45mm"
    assert any("says 20 pins" in r for r in D.process(e, "TESTPART", "u")["needs_review"])
    e["package"]["name"] = "PowerPAK-QFN-20_3x3mm"
    assert any("says 20 pins" in r for r in D.process(e, "TESTPART", "u")["needs_review"])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
