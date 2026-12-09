"""Page picking and the reads it asks for, round 2 (independent review of 2026-12-09). Each test is a general rule,
shown on the kind of datasheet or answer that exposed it, with the cases that must not change next to it. The page
texts are SYNTHETIC, laid out like the makers' pages, not copies.
    python3 -m tests.run_all test_pagepick_1209"""
import copy, json, tempfile
from pathlib import Path

from ecadlib import datasheet as D, ds_assistant as DA, ds_route as R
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


# ---------------------------------------------------------------- a family datasheet's pin diagrams, one per member
FILL = "Electrical characteristics VDD supply current typical conditions"


def _hub(order=("12", "13", "14")):
    """SYNTHETIC hub family datasheet (laid out like Microchip's USB251xB/xBi): one pin diagram per member (p7-9),
    the pin list for all three (p10-11, the second page captioned "(CONTINUED)" after its rows), the pin descriptions
    (p12), the ordering key (p46) and the package drawing (p48-49). No page names the part's package as a family word
    with a pin count the picker reads (SQFN), so the part has no own package token."""
    t = [FILL] * 57
    t[0] = "General Description\nThe USB251xB/xBi hub is a family of low-power hub controllers\nsmall footprint"
    for k, m in enumerate(order):
        t[6 + k] = (f"FIGURE 3-{k + 1}: USB25{m}B PIN DIAGRAM\nGround Pad\nUSB25{m}B/{m}Bi\n(Top View)\n"
                    "18 NC\n17 OCS_N2\n10 VDDA33\n36 VDDA33\n35 RBIAS\n" + ("Pin Configurations\n" if k == 0 else ""))
    t[9] = ("3.2 Pin List (Alphabetical)\nTABLE 3-1: USB251XB/XBI PIN LIST (ALPHABETICAL)\nSymbol Name\nPin Numbers\n"
            "USB2512B USB2513B USB2514B\nBC_EN1 Battery Charging 12\nBC_EN3 - 18 18\nNC No Connect 6 - -\n"
            "OCS_N1 Over-Current Sense 13\nPRT_DIS_M3 - - 6\nPRT_DIS_P3 - - 7")
    t[10] = ("PRTPWR1 USB Port Power 12\nPRTPWR3 - 18 18\nRBIAS USB Transceiver Bias 35\nUSBDM_DN3 - - 6\n"
             "USBDP_DN3 - - 7\nVDD33 3.3 V Digital Power 15\nVDDA33 3.3 V Analog Power 5\nXTALOUT Crystal Output 32\n"
             "TABLE 3-1: USB251XB/XBI PIN LIST (ALPHABETICAL) (CONTINUED)\nSymbol Name\nPin Numbers")
    t[11] = ("3.3 Pin Descriptions (Grouped by Function)\nTABLE 3-2: USB251XB/XBI PIN DESCRIPTIONS\nSymbol Buffer Type "
             "Description\nUSBDM_UP USBDP_UP IO-U USB Data\nVBUS_DET I Detect Upstream VBUS Power")
    t[45] = ("8.1 36-Pin SQFN (Preferred)\nOrdering information\nUSB251xB/xBi - XXX / XX\nM2 = 36-pin SQFN\n"
             "Example: USB2512B/M2 2-Port hub, 36-pin SQFN")
    t[47] = ("9.0 PACKAGE OUTLINES\nFIGURE 9-1: 36-PIN SQFN PACKAGE DRAWING\nPackage outline dimensions\n"
             "Units MILLIMETERS Dimension Limits MIN NOM MAX\nA1 0.00 0.02 0.05\nD 6.00 BSC\nE2 3.60 3.70 3.80")
    t[48] = "FIGURE 9-1: 36-PIN SQFN PACKAGE DRAWING (CONTINUED)\nRecommended land pattern\nC1 5.90\nX1 0.30"
    return t


def test_a_pin_diagram_naming_the_parts_own_member_beats_its_siblings_diagrams():
    """USB2514B-I/M2 at the default budget: round 1's pin words made the three members' diagrams (p7-9) tie, and the
    lowest page won: p7, the 2-port USB2512B's diagram, where the 4-port part's pins 6, 7, 18, 19 are NC. The page
    naming the part's own member wins a tie; a page naming only another member comes last in it."""
    texts = _hub()
    pages, why = R.pick_pages(texts, 6, "USB2514B-I/M2", "USB2514B-I/M2")
    assert 9 in pages and not {7, 8} & set(pages), (pages, why)
    # whatever the members' order in the PDF
    pages, why = R.pick_pages(_hub(("14", "13", "12")), 6, "USB2514B-I/M2", "USB2514B-I/M2")
    assert 7 in pages and not {8, 9} & set(pages), (pages, why)
    # the 2-port part gets its own diagram the same way
    pages, why = R.pick_pages(texts, 6, "USB2512B/M2", "USB2512B/M2")
    assert 7 in pages and not {8, 9} & set(pages), (pages, why)
    # a wider step still sends every member's diagram, this one's first
    pages, why = R.pick_pages(texts, 9, "USB2514B-I/M2", "USB2514B-I/M2")
    assert {7, 8, 9} <= set(pages), (pages, why)


def test_a_pin_table_continued_on_the_next_page_goes_whole_when_the_part_has_no_own_package_token():
    """USB2514B's pin list runs over p10-11, every USBDx_DNx and PRTPWRx pin and the power pins on p11; the "(continued)"
    rule needed a page naming the part's package, and SQFN is no family word the picker reads, so only p10 went."""
    texts = _hub()
    rows, own, codes, _ = R.page_scores(texts, "USB2514B-I/M2", "USB2514B-I/M2")
    assert not own and not codes, (own, codes)
    pages, why = R.pick_pages(texts, 6, "USB2514B-I/M2", "USB2514B-I/M2")
    assert {10, 11} <= set(pages) and not {7, 8} & set(pages), (pages, why)
    assert any("pin table (continued" in w for w in why[11]), why


def test_a_part_with_no_own_package_token_continues_its_pin_page_only_where_the_page_says_continued():
    """With no package token of its own nothing tells the next page apart as another member's or model's: an oscillator
    family's outline-and-pins page is followed by the next model's (Epson's SG-210STF p24, SG3225CAN p25), a pin
    diagram by another member's. Without a "(continued)" mark the next page is not sent as the pin table's rest; the
    colon caption form ("TABLE 3-1: ... (CONTINUED)", Microchip) is a mark like "Table 3-1. ... (continued)"."""
    texts = [FILL] * 20
    texts[13] = "Pin Configurations\nTOP VIEW\nTESTRS232E\nPIN NO. PIN NAME FUNCTION\n1 C1+\n2 V+\n3 C1-\n16 VCC"
    texts[14] = "TESTRS203E\nTOP VIEW\nPIN NO. PIN NAME FUNCTION\n1 T2IN\n2 T1IN\n20 V-"
    pages, why = R.pick_pages(texts, 6, "TESTRS232ECPE+", "TESTRS232ECPE+")
    assert 14 in pages and not any("continued" in w for w in why.get(15, [])), (pages, why)
    texts[14] = texts[14].replace("TESTRS203E", "TABLE 3-1: TESTRS232E PIN LIST (CONTINUED)")
    texts[13] = texts[13].replace("Pin Configurations", "TABLE 3-1: TESTRS232E PIN LIST")
    pages, why = R.pick_pages(texts, 6, "TESTRS232ECPE+", "TESTRS232ECPE+")
    assert any("pin table (continued" in w for w in why.get(15, [])), (pages, why)
    # a continued table that is no pin table (LAN8720A's buffer types, held on the pin page with its pins) is not
    texts[13] += "\nTABLE 3-2: BUFFER TYPES\nBUFFER TYPE DESCRIPTION\nIS Schmitt-triggered input"
    texts[14] = "Note 2-5 The digital signals are not 5V tolerant.\nP Power pin\nTABLE 3-2: BUFFER TYPES (CONTINUED)\n"
    pages, why = R.pick_pages(texts, 6, "TESTRS232ECPE+", "TESTRS232ECPE+")
    assert 14 in pages and not any("continued" in w for w in why.get(15, [])), (pages, why)


def test_a_pin_page_listing_the_members_names_each_of_them():
    """ "ATtiny25/45/85" names the ATtiny85 as much as the ATtiny25: such a page is the part's own member's, never one
    naming only another member that a member tie-break sends last."""
    texts = [FILL] * 12
    pin = "Pin Configurations\nTop View\nPIN NO. PIN NAME\n1 PB5\n4 GND\n8 VCC\n"
    texts[4] = pin + "TESTAV25 SOIC"
    texts[5] = pin + "TESTAV25/45/85 SOIC"
    for part, p in (("TESTAV85-20SU", 6), ("TESTAV45-20SU", 6), ("TESTAV25-20SU", 5)):
        pages, why = R.pick_pages(texts, 1, part, part)
        assert pages == [p], (part, pages, why)


def test_the_member_tie_break_needs_a_member_name_and_never_outranks_a_better_page():
    texts = _hub()
    # a part named as no member of this family (another family's MPN): the pages tie as before, lowest first
    pages, why = R.pick_pages(texts, 6, "XYZ123-I/M2", "XYZ123-I/M2")
    assert 7 in pages and not {8, 9} & set(pages), (pages, why)
    # an MPN with no suffix names no member apart from itself: as before
    pages, why = R.pick_pages(texts, 6, "USB2514BIM2", "USB2514BIM2")
    assert 7 in pages and not {8, 9} & set(pages), (pages, why)
    # the family name with its placeholder ("USB251xB") is not another member: the descriptions page stays in its tie
    # with the pages naming no member, before the other members' diagrams
    pages, why = R.pick_pages(texts, 7, "USB2514B-I/M2", "USB2514B-I/M2")
    assert {9, 12} <= set(pages) and not {7, 8} & set(pages), (pages, why)
    # a sibling's pin page that scores higher still wins on its score (a tie-break only)
    texts2 = list(texts)
    texts2[6] += "\nPin Configurations\nPIN NO. PIN NAME\nTop View"
    rows2 = R.page_scores(texts2, "USB2514B-I/M2", "USB2514B-I/M2")[0]
    assert rows2[6]["pinout"] > rows2[8]["pinout"], (rows2[6], rows2[8])
    pages, why = R.pick_pages(texts2, 6, "USB2514B-I/M2", "USB2514B-I/M2")
    assert 7 in pages, (pages, why)


# ---------------------------------------------------------------- a picture-only drawing page of another body width
HEAD, FOOT = "TESTFL080D\nTESTFL080E\n", "\nTest Silicon Inc. - www.example.com\nRev. B\n"


def _two_widths():
    """SYNTHETIC serial flash datasheet laid out like ISSI's: the 8-pin SOIC at 150 mil (N) and at 208 mil (B), each
    drawing a picture under its title only, the width printed before the family word."""
    body = "Body text about the flash memory operation, status registers and commands. " * 6
    t = [HEAD + f"{i}. SECTION {i}\n" + body + FOOT for i in range(1, 25)]
    t[0] = HEAD + "8M-BIT SERIAL FLASH MEMORY. 8-pin SOIC 150mil, 8-pin SOIC 208mil, WSON 6x5mm" + FOOT
    t[19] = HEAD + "10.1 8-PIN JEDEC 150MIL BROAD SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE (N)" + FOOT
    t[20] = HEAD + "10.2 8-PIN JEDEC 208MIL BROAD SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE (B)" + FOOT
    t[21] = HEAD + "10.3 8-CONTACT ULTRA-THIN SMALL OUTLINE NO-LEAD (WSON) PACKAGE 6X5MM (K)" + FOOT
    t[22] = (HEAD + "11. ORDERING INFORMATION\nTESTFL 080 D - J B L E\nPACKAGE Type\nN = 8-pin SOIC 150mil\n"
             "B = 8-pin SOIC 208mil\nK = 8-contact WSON 6x5mm\nTESTFL080D-JNLE 8-pin SOIC 150mil\n"
             "TESTFL080D-JBLE 8-pin SOIC 208mil" + FOOT)
    return t


def test_a_picture_page_titled_with_another_body_width_is_not_this_parts_drawing():
    """ISSI's title prints the width before the family word ("8-PIN JEDEC 150MIL ... (SOIC)"), which the width rule did
    not tie to the family: both SOIC-8 pictures scored as this package's drawing and the lowest page, the 150-mil one,
    was sent as the 208-mil part's drawing (at a budget of 3, alone; review 2026-12-09)."""
    texts = _two_widths()
    rows = R.page_scores(texts, "TESTFL080D-JBLE", "TESTFL080D-JBLE")[0]
    assert rows[20]["drawing"] >= 5 and rows[20]["own"], rows[20]
    assert rows[19]["drawing"] < 5 and rows[19]["other"] and not rows[19]["own"], rows[19]
    for budget in (3, 6):
        pages, why = R.pick_pages(texts, budget, "TESTFL080D-JBLE", "TESTFL080D-JBLE")
        assert 21 in pages and "drawing" in why[21] and 20 not in pages, (budget, pages, why)
    # the 150-mil part: its own picture, not the 208-mil one
    rows = R.page_scores(texts, "TESTFL080D-JNLE", "TESTFL080D-JNLE")[0]
    assert rows[19]["drawing"] >= 5 and rows[20]["other"], (rows[19], rows[20])
    pages, why = R.pick_pages(texts, 3, "TESTFL080D-JNLE", "TESTFL080D-JNLE")
    assert 20 in pages and 21 not in pages, (pages, why)


def test_a_bookmark_titled_with_another_body_width_is_another_packages_chapter():
    """The same titles as bookmarks over image-only pages: both were this package's chapter, and the 150-mil picture
    was sent as the 208-mil part's drawing with its own one as "drawing (continued)"."""
    texts = _two_widths()
    texts[19] = texts[20] = HEAD + FOOT
    marks = [""] * len(texts)
    marks[19] = "10. PACKAGE TYPE INFORMATION > 10.1 8-PIN JEDEC 150MIL BROAD SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE (N)"
    marks[20] = "10. PACKAGE TYPE INFORMATION > 10.2 8-PIN JEDEC 208MIL BROAD SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE (B)"
    for part, mine, theirs in (("TESTFL080D-JBLE", 21, 20), ("TESTFL080D-JNLE", 20, 21)):
        rows = R.page_scores(texts, part, part, marks=marks)[0]
        assert rows[mine - 1]["own"] and rows[theirs - 1]["other"], (part, rows[mine - 1], rows[theirs - 1])
        pages, why = R.pick_pages(texts, 3, part, part, marks=marks)
        assert mine in pages and "drawing" in why[mine] and theirs not in pages, (part, pages, why)


def test_a_picture_page_with_this_width_or_no_width_or_a_part_of_no_known_width_is_as_before():
    texts = _two_widths()
    # "200mil" and "208mil": the same 5.3 mm EIAJ body under two names
    texts[20] = texts[20].replace("208MIL", "200MIL")
    rows = R.page_scores(texts, "TESTFL080D-JBLE", "TESTFL080D-JBLE")[0]
    assert rows[20]["drawing"] >= 5 and rows[20]["own"], rows[20]
    # no width in the title: as before (the model reads the title in the picture)
    texts = _two_widths()
    texts[19] = HEAD + "10.1 8-PIN SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE (N)" + FOOT
    rows = R.page_scores(texts, "TESTFL080D-JBLE", "TESTFL080D-JBLE")[0]
    assert rows[19]["drawing"] >= 5 and rows[19]["own"], rows[19]
    # a part whose ordering key prints no width: both pictures stay its drawings, as before
    texts = _two_widths()
    texts[22] = HEAD + "11. ORDERING INFORMATION\nTESTFL080D-JNLE 8-pin SOIC\nTESTFL080D-JBLE 8-pin SOIC" + FOOT
    rows = R.page_scores(texts, "TESTFL080D-JBLE", "SOIC-8")[0]
    assert rows[19]["drawing"] >= 5 and rows[20]["drawing"] >= 5, (rows[19], rows[20])
    assert R.body_mils("SOIC 200mil") == {"SO": {200}} and R.MIL_TOL >= 8


# ---------------------------------------------------------------- a table of contents is never the second pin page
def test_a_contents_page_naming_the_package_is_not_sent_as_its_second_pin_page():
    """W25Q64JV / W25Q128JV at the default budget: the table of contents (p2) lists "Pin Configuration SOIC 208-mil",
    names the part's package and kept a quarter of a pin score, so it went as "pinout (this package)" ahead of the
    pages that score more (review 2026-12-09). It now waits its turn by its score like any other page."""
    texts = [FILL] * 30
    texts[0] = "TESTQ64 3V 64M-BIT SERIAL FLASH MEMORY\nFeatures\nStandard, Dual and Quad SPI"
    texts[1] = "Table of Contents\n" + "\n".join(f"{w} .......... {i}" for i, w in enumerate(
        ["1. General Descriptions", "2. Features", "3. Package Types and Pin Configurations",
         "3.1 Pin Configuration SOIC 208-mil", "3.2 Pin Description SOIC 208-mil", "4. Block Diagram",
         "10.1 8-Pin SOIC 208-mil (Package Code SS)"], 4))
    texts[4] = ("3.1 Pin Configuration SOIC 208-mil\nTop View\n1 /CS 8 VCC\n2 DO (IO1) 7 /HOLD (IO3)\n3 /WP (IO2) 6 CLK\n"
                "4 GND 5 DI (IO0)\n3.2 Pin Description SOIC 208-mil\nPIN NO. PIN NAME I/O FUNCTION\n1 /CS I Chip Select")
    texts[20] = ("10.1 8-Pin SOIC 208-mil (Package Code SS)\nPackage outline\nSYMBOL MILLIMETERS MIN NOM MAX\n"
                 "A 1.75 1.95 2.16\nA1 0.05 0.15 0.25\nb 0.35 0.42 0.48\nD 5.18 5.28 5.38\nE 7.70 7.90 8.10\ne 1.27 BSC")
    texts[25] = "11. ORDERING INFORMATION\nTESTQ64JV SS I Q\nPackage Type\nSS = 8-pin SOIC 208-mil\nI = Industrial"
    texts[26] = ("11.1 Valid Part Numbers and Top Side Marking\nPackage Type Density Product Number Top Side Marking\n"
                 "SS SOIC-8 208mil 64M-bit TESTQ64JVSSIQ 25Q64JVSIQ")
    rows = R.page_scores(texts, "TESTQ64JVSSIQ", "SOIC-8")[0]
    assert rows[1]["toc"] and rows[1]["own"], rows[1]
    pages, why = R.pick_pages(texts, 4, "TESTQ64JVSSIQ", "SOIC-8")
    assert 2 not in pages and {5, 21, 26, 27} <= set(pages), (pages, why)
    # with room to spare it still comes by its score, never as the package's pin page
    pages, why = R.pick_pages(texts, 6, "TESTQ64JVSSIQ", "SOIC-8")
    assert "pinout (this package)" not in why.get(2, []), (pages, why)
    # a real second pin page naming the package still goes as its pin page
    texts[5] = "3.3 Pin Description SOIC 208-mil (continued)\nPIN NO. PIN NAME I/O FUNCTION\n5 DI (IO0) I/O Data Input"
    pages, why = R.pick_pages(texts, 4, "TESTQ64JVSSIQ", "SOIC-8")
    assert any("pinout" in w for w in why.get(6, [])) and 2 not in pages, (pages, why)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)


def test_a_pitch_in_mil_in_a_title_is_no_body_width():
    """Second review 2026-12-09: the title rule took any 3-digit mil number as the family's body width, a lead pitch
    too: a 300-mil DIP part's page titled "8-Lead PDIP (100 mil pitch)" was another package's (a needless miss)."""
    for t in ("8-Lead PDIP (100 mil pitch)", "8-Lead PDIP, 100-mil pitch", "8-LEAD PDIP 100MIL PITCH",
              "8-Lead PDIP (100 mils pitch)"):
        assert not R._other_width({"DIP": {300}}, t, title=True), t
    # a body width beside a pitch is still read, and another one still makes the page another package's
    assert R._other_width({"DIP": {300}}, "8-Lead PDIP 600 mil body, 100 mil pitch", title=True)
    assert not R._other_width({"DIP": {300}}, "8-Lead PDIP 300 mil body, 100 mil pitch", title=True)
    assert R._other_width({"SO": {208}}, "8-PIN JEDEC 150MIL SOIC (N)", title=True)


@lite
def test_a_read_that_failed_is_listed_for_the_assistant_whatever_built_the_footprint(tmp_path):
    """Second review 2026-12-09: a copied answer.json that could not be set aside held the part with a DatasheetError
    naming the folder, but nothing the assistant reads listed it: not waiting (answer.json is there), and not in
    not_built, which skipped every part with a footprint from another source (the standard table's, KiCad's)."""
    from ecadlib import ds_assistant as DA
    j = {"part": "TESTPART-1", "name": "TESTPART-1", "package": "TQFP-100", "url": "https://example.com/t.pdf",
         "key": "0123456789abcdef-assistant-x-0", "n_pages": 40, "route": {"attempts": []},
         "body": {"system": "sys", "messages": [{"role": "user", "content": [{"type": "text", "text": "Read it."}]}]}}
    d = DA.request(tmp_path, j)
    (d / "answer.json").write_text("{}", encoding="utf-8")
    fp = {"source": "standard:Package_QFP:TQFP-100_14x14mm_P0.5mm"}
    why = (f"DatasheetError: the answer.json in datasheet/assistant/{d.name} is this part's earlier answer sent again "
           "for more pages, and it could not be set aside (Is a directory): delete it, or write this read's own answer "
           "there, and run again")
    state = {"TESTPART-1": {"footprint": fp, "tried": ["standard: TQFP-100", f"datasheet: failed ({why})"]}}
    (row,) = DA.rejected(tmp_path, state)
    assert row["id"] == d.name and row["why"].startswith("the answer.json in datasheet/assistant/"), row
    # a part with a footprint that only waits for a read is listed by waiting(), not here; one with no failed read
    # is not listed at all
    wait = "datasheet: waiting for your assistant to read the datasheet (read X)"
    assert DA.rejected(tmp_path, {"TESTPART-1": {"footprint": fp, "tried": [f"datasheet: failed ({why})", wait]}}) == []
    assert DA.rejected(tmp_path, {"TESTPART-1": {"footprint": fp, "tried": ["standard: TQFP-100"]}}) == []
    # a part with no footprint: as before
    assert DA.rejected(tmp_path, {"TESTPART-1": {"footprint": None, "tried": [wait]}})[0]["why"].startswith("waiting")
