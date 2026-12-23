"""The right document for a part, 2026-12-22 (why reads of the 110 and 998-part runs had no datasheet or a wrong one):
- more makers' own link patterns, and the maker's folder for a distributor copy's file name (ecadlib.maker_links);
- a guessed link whose PDF does not name the part is never read;
- a KiCad symbol's link to another maker's sheet comes last, after the Internet Archive's copies, and is said;
- a datasheet that only mentions a change notice, or has one bound in front, is not refused as a notice;
- Analog Devices' own folder for Maxim's land patterns.
No network. python3 -m tests.test_maker_links_1222"""
import tempfile

from ecadlib import datasheet as D, holds as H, maker_links as ML, outline_docs as OD
from tests import test_datasheet_batch as TB
from tests.test_datasheet_downloads import Scripted
from tests.test_distributor_copies_1119 import PLAIN, pdf
from tests.test_ds_archive_1113 import ArcHTTP, archive_on

NEX = "https://assets.nexperia.com/documents/data-sheet/{}.pdf"
DIO = "https://www.diodes.com/assets/Datasheets/{}.pdf"

# (part number, maker, a link of that maker's this part had in the 998-part run, or that a web search showed)
REAL = [
    ("BSS138BK,215", "Nexperia", NEX.format("BSS138BK")),
    ("BSS138-7-F", "Diodes Incorporated", DIO.format("BSS138")),
    ("STM32F103C8T6", "STMicroelectronics", "https://www.st.com/resource/en/datasheet/stm32f103c8.pdf"),
    ("0874380443", "Molex", "https://www.molex.com/pdm_docs/sd/874380443_sd.pdf"),
    ("744043100", "Würth Elektronik", "https://www.we-online.com/components/products/datasheet/744043100.pdf"),
]


# ---------------------------------------------------------------- 1. patterns
def test_each_pattern_gives_the_makers_real_link():
    for mpn, maker, link in REAL:
        assert link in [u for u, _ in ML.urls(mpn, [maker])], (mpn, ML.urls(mpn, [maker]))


def test_no_pattern_without_its_maker_and_few_guesses_with_it():
    for mpn, maker, _ in REAL:
        assert ML.urls(mpn, ["", None]) == [] and ML.urls(mpn, ["Vishay"]) == [], mpn
        assert len(ML.urls(mpn, [maker])) <= 2 * ML.MAX_GUESSES, ML.urls(mpn, [maker])   # (NXP and Nexperia are one here)
    assert ML.urls("NOPARTNUMBER", ["Diodes Incorporated"]) == [] == ML.urls("", ["onsemi"])
    for mpn, junk in (("1N4148WT1G", "1n41-d"), ("2N3904BU", "2n39-d")):       # a number cut short is no part
        assert not [u for u, _ in ML.urls(mpn, ["onsemi"]) if junk in u], ML.urls(mpn, ["onsemi"])


def test_a_jst_series_is_only_taken_from_the_list():
    assert [u for u, _ in ML.urls("B2B-XH-A(LF)(SN)", ["JST"])] == ["https://www.jst-mfg.com/product/pdf/eng/eXH.pdf"]
    assert ML.urls("B2B-QQ-A(LF)(SN)", ["JST"]) == []


# (part number, maker, the link's shape as KiCad 9.0.6's own symbols and footprints give it for that maker's parts)
KICAD = [
    ("LFCN-1000+", "Mini-Circuits", "https://www.minicircuits.com/pdfs/LFCN-1000+.pdf"),
    ("10118193-0001LF", "Amphenol ICC", "https://cdn.amphenol-icc.com/media/wysiwyg/files/drawing/10118193.pdf"),
    ("10118193-0001LF", "Amphenol ICC (FCI)", "https://cdn.amphenol-icc.com/media/wysiwyg/files/drawing/10118193.pdf"),
    ("USB4125-GF-A", "GCT", "https://gct.co/files/drawings/usb4125.pdf"),
    ("A4954ELPTR-T", "Allegro MicroSystems", "https://www.allegromicro.com/-/media/files/datasheets/a4954-datasheet.ashx"),
    ("ACS724KMATR-12AB-T", "Allegro", "https://www.allegromicro.com/-/media/files/datasheets/acs724kma-datasheet.ashx"),
    ("ESP32-S3-WROOM-2-N32R8V", "Espressif", "https://www.espressif.com/sites/default/files/documentation/esp32-s3-wroom-2_datasheet_en.pdf"),
    ("ESP32-C3-WROOM-02-N4", "Espressif", "https://www.espressif.com/sites/default/files/documentation/esp32-c3-wroom-02_datasheet_en.pdf"),
    ("ESP32-S3FH4R2", "Espressif", "https://www.espressif.com/sites/default/files/documentation/esp32-s3_datasheet_en.pdf"),
    ("ASP-134604-01", "Samtec", "https://suddendocs.samtec.com/prints/asp-134604-01-mkt.pdf"),
    ("BM02B-ACHSS-GAN-ETF(LF)(SN)", "JST", "https://www.jst-mfg.com/product/pdf/eng/eACH.pdf"),
    ("S2B-ZR(LF)(SN)", "JST", "https://www.jst-mfg.com/product/pdf/eng/eZH.pdf"),
    ("S2B-ZR(LF)(SN)", "JST", "https://www.jst-mfg.com/product/pdf/eng/eZR.pdf"),
    ("B4P-VH(LF)(SN)", "JST", "https://www.jst-mfg.com/product/pdf/eng/eVH.pdf"),
    ("B2PS-VH(LF)(SN)", "JST", "https://www.jst-mfg.com/product/pdf/eng/eVH.pdf"),
    ("S08B-PUDSS-1(LF)(SN)", "JST", "https://www.jst-mfg.com/product/pdf/eng/ePUD.pdf"),
    ("B08B-JWPF-SK-R", "JST", "https://www.jst-mfg.com/product/pdf/eng/eJWPF1.pdf"),
]


def test_the_shapes_kicads_own_links_have():
    for mpn, maker, link in KICAD:
        assert link in [u for u, _ in ML.urls(mpn, [maker])], (mpn, ML.urls(mpn, [maker]))
        assert ML.urls(mpn, ["Vishay"]) == []
    for mpn, maker in (("QSH-060-01-L-D-A", "Samtec"), ("SFW15R-2STE1LF", "Amphenol ICC"), ("ESP8684", "Espressif"), ("ESP32-C61HF4", "Espressif"), ("ESP32-S31", "Espressif")):
        assert ML.urls(mpn, [maker]) == [], mpn            # no shape known for these: no guess


def test_every_makers_guess_is_known_as_a_guess():
    """A guess that is not seen as one skips the check a guessed PDF must pass ("Mini-Circuits": the hyphen, 12-23)."""
    for mpn, maker, _ in KICAD:
        assert all(ML.guessed(w) for _, w in ML.urls(mpn, [maker])), maker
    for label in [p[1] for p in ML.PATTERNS] + [f[1] for f in ML.FOLDERS]:
        assert ML.guessed(f"{label} datasheet URL pattern (X)") and ML.guessed(f"{label} file name on the maker's site (X)"), label


def test_a_distributors_file_name_is_tried_in_the_makers_folder():
    copy = "https://www.mouser.com/catalog/specsheets/ds30394.pdf"
    assert DIO.format("ds30394") in [u for u, _ in ML.urls("DMG2305UX-7", ["Diodes Incorporated"], [copy])]
    assert not [u for u, w in ML.urls("DMG2305UX-7", ["Diodes Incorporated"], ["https://x.example/ds30394.pdf"])
                if "file name" in w]


def test_the_patterns_come_after_every_given_link():
    row = {"src": "mouser", "src_datasheet": "https://www.mouser.com/datasheet/2/916/x.pdf", "src_manufacturer": "Nexperia"}
    urls = D.datasheet_urls(None, {"mpn": "PMV16XNR"}, row)                    # the maker known from the part search only
    assert urls[0][0] == row["src_datasheet"] and NEX.format("PMV16XN") in [u for u, _ in urls[1:]], urls
    assert all(ML.guessed(w) for _, w in urls[1:]) and not ML.guessed(urls[0][1]), urls


def test_labels_a_person_or_a_search_gave_are_no_guess():
    for w in ("BOM", "mouser datasheet link (a distributor's copy, mouser.com)", "KiCad symbol LT8610", "web search",
              "LCSC datasheet URL pattern (C1234)", None):
        assert not ML.guessed(w), w
    assert ML.guessed("TI datasheet URL pattern (lm358)")


# ---------------------------------------------------------------- 2. a wrong guess is never read
def test_a_guess_whose_pdf_is_another_parts_is_never_read():
    link, where = NEX.format("PMV16XN"), "Nexperia datasheet URL pattern (PMV16XN)"
    with tempfile.TemporaryDirectory() as d:
        rd = D.Reader(d, d, key=TB.KEY, http=Scripted({link: [pdf("BUK7M10-40E")]}), log=None, sleep=lambda s: None, rules=PLAIN)
        try:
            j = rd.job("PMV16XNR", [(link, where)], "SOT-23", mpn="PMV16XNR")
        except D.DatasheetError as e:
            assert "a guessed link" in str(e), e
        else:
            raise AssertionError(f"read: {j['prov']}")


def test_a_guess_with_no_text_counts_only_when_its_file_is_the_whole_part():
    blank = TB.pdf_with([""])
    molex = "https://www.molex.com/pdm_docs/sd/874380443_sd.pdf"
    with tempfile.TemporaryDirectory() as d:
        st = D.PdfStore(d, Scripted({molex: [blank], NEX.format("PMV16XN"): [blank]}), sleep=lambda s: None)
        assert st.fetch(molex, "Molex datasheet URL pattern (874380443)", mpn="0874380443")[0] == blank
        try:
            st.fetch(NEX.format("PMV16XN"), "Nexperia datasheet URL pattern (PMV16XN)", mpn="PMV16XNR")
        except D.DatasheetError as e:
            assert "a guessed link" in str(e), e
        else:
            raise AssertionError("taken")
    assert ML.names_whole("https://www.jst-mfg.com/product/pdf/eng/eXH.pdf", "B2B-XH-A(LF)(SN)")
    assert not ML.names_whole("https://www.jst-mfg.com/product/pdf/eng/ePH.pdf", "B2B-XH-A(LF)(SN)")


# ---------------------------------------------------------------- 3. another maker's sheet comes last
ONSEMI = "https://www.onsemi.com/pub/Collateral/BSS138-D.PDF"
FOUND = {"datasheet": (ONSEMI, "KiCad symbol BSS138")}


def test_a_symbols_link_to_another_maker_comes_last():
    ln = {"mpn": "BSS138BK,215", "manufacturer": "Nexperia", "datasheet": NEX.format("old/BSS138BK")}
    urls = D.datasheet_urls(None, ln, None, FOUND)
    assert urls[0] == (NEX.format("old/BSS138BK"), "BOM") and len(urls) > 2, urls
    assert urls[-1] == (ONSEMI, "KiCad symbol BSS138" + D.OTHER_MAKER), urls
    # the part's own maker by either name, or no maker known: where it was
    for maker, row in (("onsemi", None), ("ON Semiconductor", None), ("", None), ("Diodes", {"src_manufacturer": "onsemi"}),
                       ("Diodes", {"src_makers": "onsemi"})):
        urls = D.datasheet_urls(None, {"mpn": "BSS138LT1G", "manufacturer": maker}, row, FOUND)
        assert urls[0] == (ONSEMI, "KiCad symbol BSS138"), (maker, urls)


@archive_on
def test_the_archives_copy_of_the_own_link_beats_another_makers_sheet():
    import json
    from ecadlib import ds_archive as AR
    own = NEX.format("BSS138BK")
    snap = f"http://web.archive.org/web/20240101000000/{own}"
    copy = f"https://web.archive.org/web/20240101000000id_/{own}"
    urls = [(own, "BOM"), (ONSEMI, "KiCad symbol BSS138" + D.OTHER_MAKER)]
    rules = {"datasheet": {"download": "plain", "handoff": "off", "web_search": False}}

    class Http(ArcHTTP):                               # one capture, of the part's own link
        def get(self, url, headers=None, **kw):
            r = super().get(url, headers=headers, **kw)
            if url.startswith(AR.API) and "BSS138BK" in url and self.answers:
                r = type(r)(200, json.dumps({"archived_snapshots": {"closest": {
                    "status": "200", "available": True, "url": snap, "timestamp": "20240101000000"}}}))
            return r
    for saved in (True, False):
        with tempfile.TemporaryDirectory() as d:
            http = Http({own: 404, copy: pdf("BSS138BK"), ONSEMI: pdf("BSS138")}, {"x": "x"} if saved else None)
            rd = D.Reader(d, d, key=TB.KEY, http=http, log=None, sleep=lambda s: None, rules=rules)
            j = rd.job("BSS138BK,215", urls, "SOT-23", mpn="BSS138BK,215")
            if saved:
                assert j["prov"].get("archived") and ONSEMI not in http.fetched, j["prov"]
            else:
                assert j["url"] == ONSEMI and j["prov"]["other_maker"] == ONSEMI, j["prov"]


def test_another_makers_sheet_is_held_for_a_person():
    from ecadlib import messages as M
    line = H.coded("ds.other_maker", "the datasheet read is another maker's (https://x/a.pdf, the KiCad symbol's link): "
                                     "no link of this part's own maker gave a PDF")
    assert H.code_of(line) == "ds.other_maker" and H.CODES["ds.other_maker"][0] == "unsure"
    assert "datasheet.other_maker" in M.CODES


# ---------------------------------------------------------------- 4. a datasheet that is no notice
ICM = ("ICM-42688-P Datasheet\nInvenSense reserves the right to change the detail specifications as may be required to\n"
       "specified Product / Process Change Notification Method\n")
NOTE = "ENGINEERING CHANGE NOTICE\nProduct Change Notification\nASTMHT series marking\n"
SHEET = "ASTMHT\nAPPLICATIONS:FEATURES:\nLow power\nSTANDARD SPECIFICATIONS:\nFrequency range\n"


def test_a_datasheet_titled_so_is_not_refused_for_a_notice_in_its_legal_words():
    assert D.not_a_datasheet([ICM], D.NEVER_DATASHEET) is None
    for t in (NOTE, "Product Change Notification\nICM-42688-P Datasheet", "Datasheet Product Change Notice\nICM-42688-P"):
        assert D.not_a_datasheet([t], D.NEVER_DATASHEET), t


def test_a_notice_bound_in_front_of_the_parts_datasheet_keeps_it():
    mpn = "ASTMHTFL-25.000MHZ-AK-E-T"
    assert D.other_document([NOTE, SHEET], mpn) is None
    assert D.other_document([NOTE], mpn) and D.other_document([NOTE, "Affected parts\nASTMHTFL-25.000MHZ\n"], mpn)
    assert D.other_document([NOTE, SHEET.replace("ASTMHT", "ABMXY")], mpn)       # another part's sheet behind it
    assert D.other_document(["RoHS Certificate of Compliance\n", SHEET], mpn)     # a certificate is refused whatever follows


def test_a_reel_code_after_a_comma_is_not_the_part():
    page = ["TOSHIBA Field Effect Transistor SSM3K15AMFV Load Switching Applications 2.5 V drive, low on-resistance"]
    assert D.mentions_part(page, "SSM3K15AMFV,L3F") is True and D.mentions_part(page, "SSM3K15AMFV,L3F(T") is True
    assert D.mentions_part(page, "SSM3K16FU,LF") is False and D.mentions_part(page, "BSS138BK,215") is False


# ---------------------------------------------------------------- 5. Maxim's land patterns at Analog Devices
def test_a_maxim_land_pattern_is_tried_in_analog_devices_folders():
    old = "https://pdfserv.maximintegrated.com/land_patterns/{}.PDF"
    page = ["PACKAGE TYPE PACKAGE CODE OUTLINE NO. LAND PATTERN NO.\n8 SO S8+2 21-0041 90-0096\n8 TDFN T822+3 21-0168 90-0065"]
    land = "https://www.analog.com/media/en/package-pcb-resources/land-pattern/{}.pdf"
    assert OD.links("90-0096", "maxim", page) == [old.format("90-0096"), land.format("soicn/90-0096"), land.format("soicw/90-0096")]
    assert OD.links("90-0065", "maxim", page) == [old.format("90-0065"), land.format("tdfn/90-0065")]
    assert OD.links("90-0065", "maxim") == [old.format("90-0065")]


if __name__ == "__main__":
    import sys
    from tests import run_all
    sys.exit(run_all.main(["test_maker_links_1222"]))
