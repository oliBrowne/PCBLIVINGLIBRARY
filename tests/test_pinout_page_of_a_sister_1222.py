"""Whose pinout is drawn (ecadlib.pin_drawing.another_name, said_otherwise; stress test of #466, 2026-12-22): a drawing
whose heading names another device or another package ('XY1235 Pin Configuration', 'TSSOP-8 Pin Configuration') was
taken for the PDF's only pinout and confirmed a symbol with the sister's pins. It must confirm nothing, whether or not
the page choice changed. Plain functions: python3 -m tests.run_all test_pinout_page_of_a_sister_1222"""
from ecadlib import pin_drawing as PD
from tests.test_pinout_page_choice_1222 import NAMES, SISTER, ask, drawn, family, pdf, plain

PROSE = [("This paragraph is ordinary running text about the converter and its use in a system with several supplies. ",
          60, 640 - 12 * i) for i in range(8)]


def test_a_drawing_titled_for_another_device_confirms_nothing():
    v = ask(family(drawn(SISTER, title="XY1235 Pin Configuration")), SISTER)        # the part is XY1234
    assert v["status"] == "unchecked" and "XY1235" in v["why"], v


def test_a_drawing_titled_for_another_package_confirms_nothing():
    v = ask(family(drawn(SISTER, title="TSSOP-8 Pin Configuration")), SISTER)       # the part is a SOIC-8
    assert v["status"] == "unchecked" and "another package" in v["why"], v


def test_control_the_parts_own_drawing_confirms():
    for title in ("XY1234 Pin Configuration", "XY1234/XY1235 Pin Configuration", "XY123x Pin Configuration",
                  "XY12xx Pin Configuration", "8-Lead PDIP, SOIC Pin Configuration", "SO8 Pin Configuration", "Pinout"):
        v = ask(family(drawn(title=title)), NAMES)
        assert v["status"] == "agreed" and "placed" not in v, (title, v)


def test_the_same_when_the_page_choice_did_not_change():
    v = lambda t, names: ask(pdf([drawn(names, title=t), plain("Notes")]), names)["status"]
    assert v("XY1235 PIN CONFIGURATION", SISTER) == "unchecked"
    assert v("XY1234 PIN CONFIGURATION", NAMES) == v("PIN CONFIGURATION", NAMES) == "agreed"


def test_each_drawing_of_a_page_has_its_own_name():
    """Both variants on one page: each agrees only under its own name, with the names above, under or inside."""
    top = [("PIN CONFIGURATION, TOP VIEW", 60, 760)]
    for up in (30, -62, -20):
        two = lambda a, b: [(t, x, y - 30 + up if i == 0 else y) for d in (drawn(NAMES, a, y=700), drawn(SISTER, b, y=500))
                            for i, (t, x, y) in enumerate(d)]
        page = pdf([top + two("XY1234", "XY1235"), plain("Notes")])
        assert ask(page, SISTER)["status"] == "unchecked", up
        assert ask(page, NAMES)["status"] == "agreed", up


def test_the_pdfs_words_against_the_drawing():
    drawing = drawn(SISTER, title="Pinout")
    for said in ("In the XY1234 pin 3 is SYNC and pin 5 is FB; see the XY1235 for the others.",
                 "In the XY1234 pins 3, 4 and 5 are SYNC, GND and FB.", "The pins of the XY1234 differ from those of the XY1235."):
        v = ask(family(drawing, [(said, 60, 720)] + PROSE), SISTER)
        assert v["status"] == "unchecked", (said, v)
    for said in ("In the XY1235 pin 3 is MODE.", "In the XY1234 pin 3 is SYNC and pin 5 is FB.", "On the XY1234 pin 3 is HIGH."):
        assert ask(family(drawn(title="Pinout"), [(said, 60, 720)] + PROSE), NAMES)["status"] == "agreed", said


def test_device_names():
    own = lambda text, part: bool(PD._device_names(text, part)[0])
    for text, part in (("LMV358/LMV324", "LMV358IDR"), ("SN74xx pinout", "SN74HC00N"), ("SN54HC595, SN74HC595", "74HC595D,118"),
                       ("TPS26600/1/2", "TPS26601PWP"), ("MCP41X1", "MCP4131-103E/SN"), ("LMV3xx Pinout", "LMV358"),
                       ("STM32G071RxT LQFP64 pinout", "STM32G071RBT6"), ("MAX22201-MAX22207", "MAX22204"),
                       ("TPS54331-Q1", "TPS54331DR"), ("AD7606 Pin Configuration", "AD7606BSTZ")):
        assert own(text, part), (text, part)
    for text, part in (("AD7606-6 Pin Configuration", "AD7606"), ("MCP41X2", "MCP4131-103E/SN"), ("LM2904 Pinout", "LM358DR"),
                       ("TPS2112A", "TPS2113APWR")):
        assert not own(text, part) and PD._device_names(text, part)[1], (text, part)
    for text in ("16-pin SOIC150-mil", "LQFP64 pinout", "SOT-23 (TO-236AB)", "LT3652EDD#PBF"):      # no device's name
        assert PD._device_names(text, "XY1234") == (0, [], []), text


def test_package_names():
    for text, pk in (("TSSOP-16", "LQFP-16"), ("16 LD 4x4 QFN", "HTSSOP-16-1EP"), ("SOIC-14 pinout", "SOIC-8_3.9x4.9mm"),
                     ("LQFP48", "LQFP-64_10x10mm_P0.5mm"), ("5-Pin SC70", "SOT-23-5")):
        assert PD.another_package(text, [pk]), (text, pk)
    for text, pk in (("8-Lead PDIP, SOIC", "SOIC-8_3.9x4.9mm"), ("8-Pin PDSO", "HVSSOP-8-1EP_3x3mm"), ("SO8 (SOT669)", "LFPAK56_SOT669"),
                     ("SOT457 (TSOP6)", "SC-74-6"), ("VSSOP", "MSOP-8"), ("4-Pin SOT-223", "SOT-223-3_TabPin2"), ("5-Pin SOT", "SOT-23-5"),
                     ("48-LEAD PLASTIC eLQFP", "LQFP-48-1EP"), ("14-Lead DSO-14", "SOIC-14"), ("CONNECT TO GROUND", "SOIC-8")):
        assert not PD.another_package(text, [pk]), (text, pk)


def test_a_page_that_says_it_draws_this_parts_pinout():
    """Lines or a picture the text layer does not read, on a page with words."""
    look = PD.Pages(b"", "XY1234", ["SOIC-8"])
    look.mpn, old = "XY1234", PD._strokes
    prose = "\n".join(t for t, _, _ in PROSE)
    try:
        for extra, share, strokes, held in (("", 0, 30, False), ("The pinout of the XY1234 is shown in the figure below.", 0, 30, True),
                                            ("XY1234 (SOIC-8)", 0, 30, True), ("XY1234 (SOIC-8)", 0, 0, False),
                                            ("Package Outline", 0.2, 0, True)):
            look.texts, look._seen, look._drawn, look._words = ["Pinout", f"{extra}\n{prose}"], {}, {}, {1: [], 2: []}
            PD._strokes = lambda data, p: (share, strokes) if p == 2 else (0, 0)
            assert bool(PD.not_alone(look, [1])) is held, (extra, share, strokes)
    finally:
        PD._strokes = old


def test_a_caption_over_several_lines_names_every_device_it_prints():
    """TI's newer sheets print one caption for both grades ('Figure 4-1. SN54XY125 J or W Package, / SN74XY125 D or PW
    Package / (Top View)'): it is the second one's drawing too (SN74AHCT125PWR, held for the first name)."""
    two = ["Figure 4-1. XY1235 J or W Package,", "XY1234 D, N, or PW Package", "(Top View)"]
    mine = lambda lines, y, dy: [(t, 260, y - dy * i) for i, t in enumerate(lines)]
    for y, dy in ((650, 12), (536, 12)):               # over the outline, and under it as those sheets print it
        page = lambda lines: pdf([drawn(NAMES, title="") + mine(lines, y, dy), plain("Notes")])
        assert ask(page(two), NAMES)["status"] == "agreed", y
        assert ask(page([two[0].rstrip(","), two[2]]), NAMES)["status"] == "unchecked", y
    lines = ["Pins", *two, "1", "Figure 4-2. XY1235 FK Package, (Top View)"]
    assert PD._captions(lines) == {3: " ".join(two)}


def test_a_section_title_excuses_no_nearer_heading():
    page = [("XY1234 PIN CONFIGURATIONS", 260, 662), ("XY1235 D Package (TOP VIEW)", 260, 650)]
    v = ask(pdf([drawn(NAMES, title="") + page, plain("Notes")]), NAMES)
    assert v["status"] == "unchecked" and "XY1235" in v["why"], v


def test_a_caption_of_another_number_of_leads_is_a_neighbours():
    """Several packages drawn on one page (ATMEGA328P: 28 PDIP beside 32 TQFP): the 32-lead caption that stands nearest
    to the 28 leads found is not theirs, where the page draws 32 leads too. It never takes a device's name with it."""
    big = [f"IO{i}" for i in range(14)]
    page = lambda title, *more: pdf([drawn(NAMES, title="") + [(title, 260, 650)] + [w for m in more for w in m], plain("Notes")])
    beside = drawn(big, title="", x=300, y=420)
    assert ask(page("14 TSSOP Top View", beside), NAMES)["status"] == "agreed"
    assert ask(page("14 TSSOP Top View"), NAMES)["status"] == "unchecked"
    assert ask(page("8 TSSOP Top View", beside), NAMES)["status"] == "unchecked"
    for title in ("XY1235 14 TSSOP Top View", "XY1235 3 x 3 DFN Pin Configuration", "3 x 3 DFN Top View", "XY1235 Rev 2 SOIC Pinout"):
        assert ask(page(title, beside), NAMES)["status"] == "unchecked", title
