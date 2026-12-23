"""The review of the maker links (2026-12-22): a link is another maker's by its site, whoever gave it; a guessed link is
asked for once, and used only when its PDF is the part's own. No network. python3 -m tests.test_maker_links_review_1222"""
import tempfile

from ecadlib import datasheet as D, maker_links as ML, providers as P
from tests import test_datasheet_batch as TB
from tests.test_datasheet_downloads import Scripted
from tests.test_distributor_copies_1119 import PLAIN
from tests.test_maker_links_1222 import ICM, NEX, NOTE, SHEET

TI = "https://www.ti.com/lit/ds/symlink/{}.pdf"
ONS = "https://www.onsemi.com/pdf/datasheet/{}-d.pdf"
BSS = "https://www.onsemi.com/pub/Collateral/BSS138-D.PDF"
pad = " and its electrical characteristics, ratings and package outline are given in this data sheet"


def par(**kv):
    return {"parameters": [{"name": k.replace("_", " "), "value": v} for k, v in kv.items()]}


def refused(fn):
    try:
        got = fn()
    except D.DatasheetError as e:
        return str(e)
    raise AssertionError(f"taken: {got}")


def reader(d, pdfs, **kw):
    return D.Reader(d, d, key=TB.KEY, http=Scripted(pdfs), log=None, sleep=lambda s: None, **kw)


# ---------------------------------------------------------------- whose link it is
def test_patterns_are_built_for_the_parts_own_maker_only():
    for mpn, maker, link in (("NE555D", "STMicroelectronics", TI.format("ne555")), ("LM317T", "ST", TI.format("lm317")),
                             ("LM2903DT", "STMicroelectronics", TI.format("lm393")), ("LM358DT", "ST", TI.format("lm358")),
                             ("74LVC1G14SE-7", "Diodes Incorporated", "https://www.ti.com/lit/sg/scyt129e/scyt129e.pdf"),
                             ("MC74HC595ADR2G", "onsemi", TI.format("sn74hc595"))):
        urls = D.datasheet_urls(None, {"mpn": mpn, "manufacturer": maker}, None, {"datasheet": (link, "KiCad symbol X")})
        assert [u for u, _ in urls if "ti.com" in u] == [link] and len(urls) > 1, (mpn, urls)
        assert urls[-1] == (link, "KiCad symbol X" + D.OTHER_MAKER), (mpn, urls)
    # no maker known, or only a word for none: the link's site still tells
    for maker in ("", "N/A", "Generic"):
        urls = D.datasheet_urls(None, {"mpn": "NE555DR", "manufacturer": maker, "datasheet": TI.format("x")}, None, {})
        assert urls[0] == (TI.format("x"), "BOM") and TI.format("ne555") in [u for u, _ in urls[1:]], (maker, urls)
    # the part search's maker counts, as for every other pattern
    urls = D.datasheet_urls(None, {"mpn": "NE555DR"}, {"src_manufacturer": "TI(德州仪器)"}, {})
    assert TI.format("ne555") in [u for u, _ in urls], urls


def test_another_makers_link_is_known_by_its_site_whoever_gave_it():
    # `datasheet batch plan.json`: the plan kept the KiCad symbol's link as ComponentLink2URL
    item = par(Manufacturer="Nexperia", Manufacturer_Part_Number="BSS138BK,215", ComponentLink2URL=BSS)
    for found in ({}, {"datasheet": (BSS, "KiCad symbol BSS138")}):
        urls = D.datasheet_urls(item, {"datasheet": "", "lcsc": ""}, {}, found)
        assert len(urls) > 1 and urls[-1][0] == BSS and urls[-1][1].endswith(D.OTHER_MAKER), urls
        assert [u for u, _ in urls].count(BSS) == 1, urls


def test_a_makers_new_owner_is_no_other_maker():
    for maker, link in (("C&K", "https://www.littelfuse.com/a.pdf"), ("C&K Switches", "https://www.littelfuse.com/a.pdf"),
                        ("Xilinx", "https://www.xilinx.com/a.pdf"), ("AMD", "https://docs.xilinx.com/a.pdf"),
                        ("AMD Xilinx", "https://www.xilinx.com/a.pdf")):
        assert not D.other_makers(link, [maker]), maker
    assert D.other_makers("https://www.littelfuse.com/a.pdf", ["Vishay"])
    assert not P.same_maker("C&K", "CKD") and not P.same_maker("C&K", "Vishay")


def test_a_read_of_another_makers_sheet_says_so_by_every_route():
    where = "BOM" + D.OTHER_MAKER
    with tempfile.TemporaryDirectory() as d:          # sent as links: the first cannot be fetched, the next is another maker's
        own = "https://www.nexperia.com/x/BSS138BK.pdf"
        rd = reader(d, {own: [403], BSS: [403]}, rules=PLAIN)
        j = rd.job("BSS138BK", [(own, "BOM"), (BSS, where)], "SOT-23", mpn="BSS138BK")
        assert j["url"] == own and not j["prov"].get("other_maker"), j["prov"]
        nxt = rd._next_link(j, "API HTTP 400: invalid_request_error: Unable to download the file")
        assert nxt["url"] == BSS and nxt["prov"]["other_maker"] == BSS, nxt["prov"]
    with tempfile.TemporaryDirectory() as d:          # the only PDF there is, and it does not name the part
        rd = reader(d, {BSS: [TB.pdf_with(["2N7002 N-channel transistor" + pad])]}, rules=PLAIN)
        j = rd.job("BSS138BK", [(BSS, where)], "SOT-23", mpn="BSS138BK")
        assert j["prov"].get("other_maker") == BSS and j["prov"].get("unnamed"), j["prov"]


# ---------------------------------------------------------------- notices
def test_a_notice_under_a_datasheets_title_is_still_a_notice():
    for t in ("LM358 Datasheet\nEnd of Life Notification\nfor all parts", "BSS138 Datasheet\nCertificate of Compliance\n",
              "LM358 Datasheet\nTexas Instruments Product Discontinuation Notice"):
        assert D.other_document([t], "LM358"), t
    assert D.other_document([ICM], "ICM-42688-P") is None
    eol = "End of Life Notification\nLM358DR and others\n"
    for page in ("Description\nApplications\nLM358DR dual amplifier, last order date\n",
                 "Affected part LM358DR\nFeatures\nElectrical Characteristics\nno change; see the Product Change Notification\n"):
        assert D.other_document([eol, page], "LM358DR"), page
    assert D.other_document([NOTE, SHEET], "ASTMHTFL-25.000MHZ-AK-E-T") is None


# ---------------------------------------------------------------- guessed links
def test_a_drawing_with_no_text_is_judged_by_the_file_it_came_from():
    asked, blank = "https://www.molex.com/pdm_docs/sd/874380443_sd.pdf", TB.pdf_with([""])
    for final, ok in ((asked, True), ("https://www.molex.com/content/874380443_sd.pdf", True),
                      ("https://www.molex.com/general-catalog.pdf", False)):
        class Moved(Scripted):
            def get_bytes(self, url):
                s, data, ctype, _, err = super().get_bytes(url)
                return s, data, ctype, final, err
        with tempfile.TemporaryDirectory() as d:
            get = lambda: D.PdfStore(d, Moved({asked: [blank]}), sleep=lambda s: None).fetch(
                asked, "Molex datasheet URL pattern (874380443)", mpn="0874380443")
            for _ in range(2):                        # and again from the cache
                assert get()[0] == blank if ok else "a guessed link" in refused(get), final
    page = b"<html><a href='/general-catalog.pdf'>Datasheet</a></html>"
    with tempfile.TemporaryDirectory() as d:          # a page at the guessed address, linking something else
        st = D.PdfStore(d, Scripted({asked: [(200, page, {})], "https://www.molex.com/general-catalog.pdf": [blank]}),
                        sleep=lambda s: None)
        assert "a guessed link" in refused(lambda: st.fetch(asked, "Molex datasheet URL pattern (874380443)", mpn="0874380443"))


def test_a_guess_is_asked_once_and_never_sent_unseen():
    own, guess, pattern = "https://www.nexperia.com/x/PMV16XN.pdf", NEX.format("PMV16XN"), "Nexperia datasheet URL pattern (PMV16XN)"
    for answer in (403, 503, "ReadTimeout: timed out", "ConnectionResetError(10054)"):
        with tempfile.TemporaryDirectory() as d:
            asked = []
            rd = reader(d, {own: [404], guess: [answer]}, rules={"datasheet": {"web_search": False}})
            way = lambda url, part: asked.append(url) or (403, None, "", url, None)
            rd.store.ways, rd.store.missing = ["headers", "browser"], {}
            rd.store.fns.update(headers=way, browser=way)
            rd.store.handoff = object()               # a person who could be asked: not for a guess
            from ecadlib import ds_archive as AR
            old, AR.lookup = AR.lookup, lambda url, *a, **k: asked.append(url) or (None, "no copy")
            try:
                assert "no datasheet link gave a PDF" in refused(lambda: rd.job("PMV16XNR", [(own, "BOM"), (guess, pattern)], "SOT-23", mpn="PMV16XNR"))
            finally:
                AR.lookup = old
            assert rd.store.http.fetched.count(guess) == 1 and guess not in asked, (answer, asked)
            assert guess not in [r[0] for r in rd.store.refusals], answer
    with tempfile.TemporaryDirectory() as d:          # beside a link somebody gave, which may go as a link
        rd = reader(d, {own: [403], guess: [403]}, rules=PLAIN)
        j = rd.job("PMV16XNR", [(own, "BOM"), (guess, pattern)], "SOT-23", mpn="PMV16XNR")
        assert j["url"] == own and not j["more_urls"], j["more_urls"]


def test_at_most_two_guesses_a_maker():
    copy = "https://www.mouser.com/catalog/specsheets/ds30394.pdf"
    for mpn, maker in (("MMBT2222AWT1G", "onsemi"), ("ZXMN3A01FTA", "Diodes Incorporated"), ("PEC11R-4215F-S0024", "Bourns"),
                       ("BC847BWT1G", "onsemi"), ("LM358DT", "ST")):
        urls = D.datasheet_urls(None, {"mpn": mpn, "manufacturer": maker}, {"src_datasheet": copy}, {})
        n = [u for u, w in urls if ML.guessed(w)]
        assert 1 <= len(n) <= 2, (mpn, n)
    # the best two are kept: onsemi's own names for these files
    for mpn, stem in (("MMBT2222AWT1G", "mmbt2222awt1"), ("NCP1117ST33T3G", "ncp1117"), ("MC74HC595ADR2G", "mc74hc595a")):
        assert ONS.format(stem) in [u for u, _ in ML.urls(mpn, ["onsemi"])], (mpn, ML.urls(mpn, ["onsemi"]))


def test_a_guess_must_be_the_parts_own_sheet_not_a_relatives():
    # another part's sheet that only says which part it replaces: refused
    page = "PMV20XNE\n20 V, N-channel Trench MOSFET\n{} PMV16XN\nLow threshold voltage" + pad
    for word in ("Replaces", "This product replaces the", "Replacement for", "Supersedes", "Recommended replacement of"):
        with tempfile.TemporaryDirectory() as d:
            url = NEX.format("PMV16XN")
            st = D.PdfStore(d, Scripted({url: [TB.pdf_with([page.format(word)])]}), sleep=lambda s: None)
            assert "a guessed link" in refused(lambda: st.fetch(url, "Nexperia datasheet URL pattern (PMV16XN)", mpn="PMV16XNR")), word
    # a sheet of the family that never prints the part (its other package, SOT-23): the last resort, and flagged
    for mpn, stem, text in (("MMBT2222AWT1G", "mmbt2222", "MMBT2222LT1G, MMBT2222ALT1G General Purpose Transistors SOT-23"),
                            ("BC847BWT1G", "bc847", "BC846ALT1G Series BC847BLT1G General Purpose Transistors SOT-23")):
        url, where = ONS.format(stem), f"onsemi datasheet URL pattern ({stem})"
        with tempfile.TemporaryDirectory() as d:
            j = reader(d, {url: [TB.pdf_with([text + pad])]}, rules=PLAIN).job(mpn, [(url, where)], "SC-70", mpn=mpn)
            assert "doesn't mention" in (j["prov"].get("unnamed") or ""), j["prov"]
    # the part's own: printed whole, or without its reel code; on a late page too
    for mpn, pages in (("MMBT2222AWT1G", ["MMBT2222AWT1G General Purpose Transistor" + pad]),
                       ("PMV16XNR", ["PMV16XN 20 V, N-channel Trench MOSFET" + pad]),
                       ("BUK7M10-40EX", ["BUK7M10-40E N-channel MOSFET" + pad]),
                       ("TPS26600PWPR", ["TPS2660x industrial eFuse" + pad] * 6 + ["Orderable device TPS26600PWPR"])):
        with tempfile.TemporaryDirectory() as d:
            url = ONS.format("x")
            j = reader(d, {url: [TB.pdf_with(pages)]}, rules=PLAIN).job(mpn, [(url, "onsemi datasheet URL pattern (x)")], "X", mpn=mpn)
            assert not j["prov"].get("unnamed"), (mpn, j["prov"])


def test_a_package_letter_is_no_reel_code():
    """BAT54J,115 (two pins, SOD-323F) took the sheet of BAT54 (three pins, SOT-23) as its own when its own link failed: the J
    counted as a reel (stress test 2026-12-23)."""
    for mpn, sheet, own in (("BAT54J,115", "BAT54", False), ("BAT54J", "BAT54", False), ("PMEG3010EJ", "PMEG3010E", False),
                            ("BC847R,215", "BC847", False), ("BAT54J,115", "BAT54J", True), ("PMV16XN,215", "PMV16XN", True),
                            ("PMV16XNR", "PMV16XN", True)):
        assert bool(ML._printed([f"{sheet} product data sheet"], mpn)) is own, (mpn, sheet)


if __name__ == "__main__":
    import sys
    from tests import run_all
    sys.exit(run_all.main(["test_maker_links_review_1222"]))
