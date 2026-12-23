"""Which of a page's pinout drawings is this part's, by its caption (ecadlib.drawing_caption; held parts LT1761ES5-3.3,
MCP4131, MIC2009, 2026-12-23), the maker's list of pin styles (ecadlib.case_style; FDV301N) and a trimmer's schematic
(pin_sources._trimmer; TC33X-2). Every planted wrong case has to stay held.
Plain functions: python3 -m tests.run_all test_drawing_caption_1223"""
from ecadlib import case_style as CS, drawing_caption as DC, pin_drawing as PD, pin_sources as PS, pin_text as PT
from tests.fixtures_lite import no_scan
from tests.test_pinout_page_choice_1222 import pdf, plain

POT = ["CSB", "SCK", "SDIO", "VSS", "POA", "POW", "POB", "VDD"]
RHEO = ["CSB", "SCK", "SDIN", "VSS", "POW", "POB", "SDOUT", "VDD"]
SOIC = ("SOIC-8",)
TOP = [("Package Types (top view)", 60, 760)]
SAYS = [("The XY4131 and the XY4132 are digital potentiometers.", 60, 740)]


def drawing(names, x, y, caption=None, package="PDIP, SOIC, MSOP", under=False):
    """A two-row outline with its caption over it and its package under it (under: the other way round)."""
    half, out = len(names) // 2, []
    for i, n in enumerate(names):
        left, row = i < half, i if i < half else len(names) - 1 - i
        out += [(str(i + 1), x if left else x + 24, y - 10 * row), (n, x - 24 if left else x + 32, y - 10 * row)]
    low = y - 10 * half - 8
    return out + [(t, x - 12, at) for t, at in ((caption, low if under else y + 24), (package, y + 20 if under else low)) if t]


def ask(page, names, part="XY4131-103E/SN", package=SOIC):
    return PS.check_pdf(pdf([TOP + SAYS + page, plain("Notes")]), list(zip("12345678", names)), pin_count=len(names),
                        part=part, package=package, blank=True)


def two(a="XY41X1", b="XY41X2", **k):
    return drawing(POT, 120, 600, a, **k) + drawing(RHEO, 330, 600, b, **k)


@no_scan
def test_the_caption_chooses_among_sisters():
    v = ask(two(), POT)
    assert v["status"] == "agreed" and "XY41X1" in v["where"], v
    assert ask(two(), RHEO)["status"] != "agreed"                                 # the sister's pins on this part
    assert ask(two(), RHEO, "XY4132-103E/SN")["status"] == "agreed"
    assert ask(two(), POT, "XY4132-103E/SN")["status"] != "agreed"
    assert ask(two(under=True), POT)["status"] == "agreed"                         # captions under the drawings


@no_scan
def test_swapped_names_and_captions_stay_held():
    swapped = POT[:4] + ["POW", "POA"] + POT[6:]
    assert ask(two(), swapped)["status"] != "agreed"
    assert ask(two(a="XY41X2", b="XY41X1"), POT)["status"] != "agreed"             # (the read took the first drawing)


@no_scan
def test_a_wildcard_never_fits_a_sister_and_two_fits_choose_none():
    for a, b in (("XY41XX", "XY41X1"), ("XY41X1", "XY41X1"), ("XY413X", "XY41X1")):
        assert ask(two(a, b), POT)["status"] != "agreed", (a, b)
    both = two("XY41X1", "XY41X1A")
    assert ask(both, POT)["status"] == "agreed" and ask(both, RHEO)["status"] != "agreed"
    assert ask(both, POT, "XY4131AT-103E/SN")["status"] != "agreed"                # both captions fit
    assert ask(two("XY41X1 - XY41X9", "XY42X2"), POT)["status"] != "agreed"        # a range is no name
    assert ask(two(b="XY41X2 or XY4131"), POT)["status"] != "agreed"


@no_scan
def test_a_variant_the_caption_does_not_name_is_not_the_captions():
    for says, part in (("The XY4131A has its P0 pins turned.", "XY4131A-103E/SN"),
                       ("Order XY4131B/SN or XY4131/SN.", "XY4131B/SN")):
        assert ask(two() + [(says, 60, 700)], POT, part)["status"] != "agreed", part
    assert ask(two(), POT, "XY4191-103E/SN")["status"] != "agreed"                 # a device this PDF does not print


@no_scan
def test_a_page_whose_captions_and_drawings_do_not_go_together_chooses_none():
    rows = lambda k: drawing(POT, 120, 640, None if k == 0 else "XY41X1") + drawing(RHEO, 120, 480, None if k == 1 else "XY41X2")
    assert ask(rows(2), POT)["status"] == "agreed"
    assert ask(rows(0), RHEO)["status"] != "agreed" and ask(rows(1), POT)["status"] != "agreed"
    # captions under their drawings, read as captions over the next one: the sister's
    below = drawing(RHEO, 120, 640, "XY41X2", under=True, package=None) + drawing(POT, 120, 560, "XY41X1", under=True, package=None)
    assert ask(below, RHEO)["status"] != "agreed"
    # a sentence names another device nearer to the drawing than its caption
    assert ask(two() + [("XY4132 has this pinout", 120, 612)], POT)["status"] != "agreed"


@no_scan
def test_the_package_at_the_drawing_must_be_the_parts():
    assert ask(two(package="3x3 DFN"), POT)["status"] != "agreed"
    assert ask(two(package=None), POT)["status"] != "agreed"
    # one caption over two packages with other numbers: the SOIC's
    turned = POT[::-1]
    page = drawing(POT, 120, 600, "XY41X1", "SOIC") + drawing(turned, 330, 600, None, "3x3 DFN") + drawing(RHEO, 120, 440, "XY41X2", "SOIC")
    assert ask(page, POT)["status"] == "agreed" and ask(page, turned)["status"] != "agreed"


def test_what_a_caption_fits():
    fit = lambda name, part: DC.fits(name, part)
    assert fit("MCP41X1", "MCP4131-103E/SN") and fit("MCP41X2", "MCP4131-103E/SN") is False
    assert fit("MIC20X9", "MIC2009YM6-TR") and fit("MIC2009A", "MIC2009YM6-TR") is False and fit("MIC20X7", "MIC2009YM6-TR") is False
    assert fit("LT1761-X", "LT1761ES5-3.3#TRMPBF") and fit("LT1761-BYP", "LT1761ES5-3.3#TRMPBF") is False
    assert fit("LT1761-X", "LT1761ES5-SD") is False and fit("LT1761-X", "LT1761ES5") is False
    assert fit("STM32G071RXT", "STM32G071RBT6") is None                            # an X where the number has a letter
    assert fit("XY413X", "XY41312") is False                                       # the number goes on in a digit
    assert DC.names_of("MIC20X7/20X8", "MIC2007YM6") == ["MIC20X7", "MIC20X8"]
    assert DC.names_of("MCP41XX devices offer a wide", "MCP4131") == [] == DC.names_of("P0B", "MCP4131")
    order = ["LT1761ES5-BYP#PBF LT1761ES5-SD#PBF LT1761ES5-3.3#PBF, the LT1761 series"]
    why = lambda t, p="LT1761ES5-3.3#PBF": DC.variant("LT1761-X", p, t, ["TSOT-23-5"], ["LT1761-BYP", "LT1761-SD"])
    assert why(order) is None and why(order, "LT1761ES5-5#PBF")                    # this very number is not on the list
    assert why([order[0].replace("ES5-SD", "")])                                   # '-SD' is no order code


def test_which_doubts_the_captions_answer():
    assert DC.only_choice("Page 1 covers several variants. The MCP41X2 drawing next to it differs (SDI at 3).")
    assert DC.only_choice("These drawings are identical; which family drawing applies is inferred from the similar name.")
    for t in ("The label at pin 5 is hard to read.", "The drawing's pin 3 number is inferred and unclear.", "The pins differ by revision.",
              "I guess the drawing is the right variant."):
        assert not DC.only_choice(t), t


def _read(names, notes, title="SOIC"):
    n = len(names)
    side = lambda i: ("left", i + 1) if i < n // 2 else ("right", n - i)
    return {"found": True, "title": title, "view": "top", "printed": True, "connections": {}, "notes": notes, "instructions": [],
            "terminals": [{"number": str(i + 1), "label": x, "side": side(i)[0], "position": side(i)[1]} for i, x in enumerate(names)]}


@no_scan
def test_a_second_read_that_doubts_only_the_choice():
    data = pdf([TOP + SAYS + two(), plain("Notes")])
    said = "The page covers several variants; which drawing applies is inferred from the part number."
    j = lambda names, notes=said, part="XY4131-103E/SN", read=None: PD.judge(
        _read(read or names, notes), list(zip("12345678", names)), "other", ["SOIC-8"], data, [1], part=part)["status"]
    assert j(POT) == "agreed" and j(POT, "") == "agreed"
    assert j(RHEO) != "agreed" and j(RHEO, "") != "agreed"                         # both reads took the sister's drawing
    assert j(POT, part="XY4132-103E/SN") != "agreed" and j(POT, said + " Pin 5 is hard to read.") != "agreed"


STYLES = "CASE 318 ISSUE AU STYLE 1 THRU 5: CANCELLED STYLE 6: PIN 1. BASE 2. EMITTER 3. COLLECTOR STYLE 7: PIN 1. EMITTER 2. BASE " \
         "3. COLLECTOR STYLE 8: PIN 1. SOURCE 2. DRAIN 3. GATE STYLE 9: PIN 1. GATE 2. SOURCE 3. DRAIN STYLE 10: PIN 1. GATE 2. DRAIN 3. SOURCE"
FRONT = "XYV301N N-Channel SOT-23 CASE 318-08"
FET = [("D", 503, 700), ("G", 465, 620), ("S", 545, 620)]


def _order(front=FRONT, listed=STYLES, at=FET):
    return CS.fet_order({1: front, 2: listed}, [(t, x, y, x - 3, x + 3, 7.0) for t, x, y in at])


def test_a_mosfets_style_is_the_one_with_its_lone_lead_on_3():
    assert _order() == "GSD"
    swap = lambda a, b: [({a: b, b: a}.get(t, t), x, y) for t, x, y in FET]
    assert _order(at=swap("G", "S")) is None                                       # source left: no style has S G D
    assert _order(at=swap("D", "S")) == "GDS" and _order(at=swap("D", "G")) is None
    assert _order(at=[(t, x, 1300 - y) for t, x, y in FET]) is None                # the lone lead below
    assert _order(at=FET + [(t, x - 300, y - 300) for t, x, y in swap("G", "S")]) is None


def test_a_style_list_not_read_whole_proves_nothing():
    assert _order(listed=STYLES.replace("STYLE 7:", "STYLE 7;")) is None
    assert _order(listed=STYLES.replace("CASE 318 ", "CASE 419 ")) is None
    assert _order(listed=STYLES + " STYLE 11: PIN 1. SOURCE 2. GATE 3. DRAIN") is None      # two styles fit
    assert _order(front=FRONT + " CASE 419-04") is None and _order(front="XYV301N TSOP-6 CASE 527AG") is None
    assert _order(front=FRONT + " STYLE 6") is None


def _trim(a="CCW", b="WIPER", c="CW", extra=(), at=(("1", 254, 90), ("3", 336, 90), ("2", 295, 110))):
    page = [(a, 230, 90), (b, 303, 110), (c, 345, 90), *at, *extra]
    return pdf([page, plain("Notes")])


@no_scan
def test_a_trimmers_schematic():
    ask3 = lambda data, names=("CCW", "WIPER", "CW"): (PS._trimmer(data, list(zip("123", names))) or {}).get("status")
    assert ask3(_trim()) == "agreed"
    assert ask3(_trim(), ("CW", "WIPER", "CCW")) is None and ask3(_trim("CW", "WIPER", "CCW")) is None
    assert ask3(_trim(extra=[("CW", 100, 300), ("2", 90, 300)])) is None            # a second schematic
    assert ask3(_trim(at=(("1", 254, 90), ("3", 336, 90), ("2", 295, 110), ("5", 236, 98)))) is None
    assert ask3(_trim(at=(("1", 254, 90), ("3", 336, 90), ("2", 295, 150)))) is None
