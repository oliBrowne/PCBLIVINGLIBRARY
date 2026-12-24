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
LIST = plain("Order: XY4131-103E/SN XY4132-103E/SN XY4151-103E/SN")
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
    return PS.check_pdf(pdf([TOP + SAYS + page, LIST]), list(zip("12345678", names)), pin_count=len(names),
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
    data = pdf([TOP + SAYS + two(), LIST])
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


def _trim(a="CCW", b="WIPER", c="CW", extra=(), at=(("1", 254, 90), ("3", 336, 90), ("2", 295, 110)), title="XY33 Trimming Potentiometer XY33X-2"):
    page = [(title, 60, 760), (a, 230, 90), (b, 303, 110), (c, 345, 90), *at, *extra]
    return pdf([page, plain("Notes")])


@no_scan
def test_a_trimmers_schematic():
    ask3 = lambda data, names=("CCW", "WIPER", "CW"), part="XY33X-2-103E": (PS._trimmer(data, list(zip("123", names)), part) or {}).get("status")
    assert ask3(_trim()) == "agreed"
    assert ask3(_trim(), ("CW", "WIPER", "CCW")) is None and ask3(_trim("CW", "WIPER", "CCW")) is None
    assert ask3(_trim(extra=[("CW", 100, 300), ("2", 90, 300)])) is None            # a second schematic
    assert ask3(_trim(at=(("1", 254, 90), ("3", 336, 90), ("2", 295, 110), ("5", 236, 98)))) is None
    assert ask3(_trim(at=(("1", 254, 90), ("3", 336, 90), ("2", 295, 150)))) is None
    # another part's sheet, another model of the series
    assert ask3(_trim(), part="PV36W103C01B00") is None and ask3(_trim(), part="XY33Z-2-103E") is None and ask3(_trim(), part="XY331X-2") is None
    assert ask3(_trim(title="XY33 Trimming Potentiometer"), part="XY33Z-2-103E") == "agreed"


# ---------------------------------------------------------------- what an attack on these rules found (2026-12-23)
REG = ["VIN", "GND", "EN", "ILIM", "PG", "REF", "SS", "VOUT"]
SIS = ["VIN", "GND", "EN", "ILIM", "SYNC", "NC", "PG", "VOUT"]
NOTE = [("The XY4131 and the XY4132 are regulators of 3.3 V and 5 V.", 60, 740)]
PAIR = drawing(REG, 120, 600, "XY4131", "SOIC") + drawing(SIS, 330, 600, "XY4132", "SOIC")


def _table(say=None, y=440):
    rows = [("Pin Functions", 60, y + 30), ("Pin", 60, y + 14), ("Name", 100, y + 14), ("Function", 160, y + 14)]
    for i, n in enumerate(REG):
        rows += [(str(i + 1), 60, y - 14 * i), (n, 100, y - 14 * i), ((say or {}).get(n, "Signal of the regulator."), 160, y - 14 * i)]
    return rows


def _reg(*pages, names=REG, part="XY4131-3.3"):
    return PS.check_pdf(pdf(list(pages)), list(zip("12345678", names)), pin_count=8, part=part, package=SOIC, blank=True)["status"]


@no_scan
def test_a_pin_the_sheet_calls_active_low_does_not_go_out_unmarked():
    first, notes = TOP + NOTE + PAIR, plain("Notes")
    assert _reg(first, notes) == "agreed" and _reg(first + _table(), notes) == "agreed" and _reg(first, _table()) == "agreed"
    for say in ("Enable input, active low.", "Enable. Active-LOW logic input."):
        assert _reg(first + _table({"EN": say}), notes) != "agreed" and _reg(first, _table({"EN": say})) != "agreed", say
    for say in ("EN is an active-low enable input.", "Pull EN low to turn on the regulator.", "The enable input is active low.", "EN is asserted low.", "Low level enables the regulator (EN).", "EN = 0: on, EN = 1: off.", "Inverted enable input EN.",
                "Drive the active low EN pin with a logic signal.", "The /EN input has a pull-up.", "The EN# input has a pull-up.",
                "The nEN input has a pull-up.", "A logic low on EN enables the output."):
        assert _reg(first + [(say, 60, 440)], notes) != "agreed" and _reg(first, notes, [(say, 60, 700)]) != "agreed", say
    for say in ("Enable, active high or active low.", "Pull EN low to shut down the regulator."):
        assert _reg(first + [(say, 60, 440)], notes) == "agreed", say
    low = ["~{EN}" if n == "EN" else n for n in REG]
    assert not PS.low_unmarked(pdf([_table({"EN": "Enable input, active low."})]), list(zip("12345678", low)))


@no_scan
def test_the_captioned_drawing_of_a_second_read_holds_it_too():
    j = lambda say: PD.judge(_read(REG, ""), list(zip("12345678", REG)), "other", ["SOIC-8"], pdf([TOP + NOTE + PAIR, _table({"EN": say})]),
                             [1], part="XY4131-3.3")
    assert j("Enable input.")["status"] == "agreed", j("Enable input.")
    assert "active low" in j("Enable input, active low.")["why"]


@no_scan
def test_a_plain_caption_is_not_a_variants():
    order = [("Order: XY4131ES XY4131ES-SD XY4131-SD XY4132ES XY4131T XY4131-1", 60, 440)]
    first, notes = TOP + NOTE + PAIR + order, plain("Notes")
    for part in ("XY4131-SD", "XY4131ES-SD", "XY4131ES-SD#TRPBF", "XY4131T", "XY4131-1", "XY4131/SD", "XY4131 SD", "XY4131#SD", "XY4131\u2011SD", "XY4131-2.8", "XY4131-E/SN", "XY4131-103E/SN"):
        assert _reg(first, notes, part=part) != "agreed", part
    assert _reg(first, notes, part="XY4131-5") == "agreed" and _reg(first, notes, part="XY4131-3.3-TR") == "agreed"
    assert _reg(first, notes, part="XY4131ES-3.3") == "agreed"                      # (ES follows the XY4132 too: a package)
    assert _reg(first + [("XY4131SD", 60, 420)], notes, part="XY4131SD") != "agreed"
    assert _reg(first, [("E = -40\260C to +125\260C", 60, 700)], part="XY4131-E/SN") == "agreed"
    assert _reg(first + [("The XY4131-3.3 has pins 5 and 6 exchanged.", 60, 420)], notes) != "agreed"


@no_scan
def test_other_pages_drawings_that_fit_the_number_are_compared():
    other = lambda names, cap, package="SOIC": TOP + drawing(names, 120, 600, cap, package)
    first = TOP + NOTE + PAIR
    assert _reg(first, other(REG, "XY4131")) == "agreed"
    assert _reg(first, other(SIS, "XY4131")) != "agreed" and _reg(first, other(SIS, "XY4131-3.3")) != "agreed"
    assert _reg(first, other(SIS, "XY4131", "DFN 3 x 3")) == "agreed"                                 # its other package
    assert _reg(first, other(SIS, "XY4131-SD"), part="XY4131-SD") != "agreed"
    alone = drawing(SIS, 120, 600, "XY4131 SD", "SOIC") + drawing(SIS, 330, 600, "XY4132", "SOIC")
    assert _reg(TOP + NOTE + alone + [("Order XY4131ES-SD", 60, 440)], plain("Notes"), names=SIS) != "agreed"


@no_scan
def test_a_fet_whose_number_goes_on_in_another_devices_letter():
    leads = [("D", 300, 640), ("G", 280, 600), ("S", 320, 600)]
    def fet(front, part, more="Notes"):
        data = pdf([[(front, 60, 760), ("SOT-23 CASE 318", 60, 740)] + leads,
                    [("SOT-23 CASE 318 ISSUE AT", 60, 760), ("STYLE 1: PIN 1. BASE 2. EMITTER 3. COLLECTOR STYLE 2: PIN 1. GATE 2. SOURCE 3. DRAIN", 60, 700)],
                    plain(more)])
        return (CS.check(data, list(zip("123", "GSD")), part, ("SOT-23",)) or {}).get("status")
    front = "ABC301N N-Channel MOSFET"
    assert fet(front, "ABC301N") == fet(front, "ABC301NT1G") == fet(front, "ABC301NLT1G") == "agreed"
    for part in ("ABC301NR", "ABC301NRT1G", "ABC301N-R", "ABC301NR2"):
        assert fet(front, part) is None and fet(front + ". ABC301NR: gate and source exchanged", part) is None, part
        assert fet(front, part, "Order ABC301NR") is None, part


# ---------------------------------------------------------------- what the second attack found (2026-12-24)
@no_scan
def test_an_adjustable_devices_drawing_is_no_fixed_voltages():
    def out(pin, part, a="XY4131", say=()):
        names = [pin if n == "REF" else n for n in REG]
        page = drawing(names, 120, 600, a, "SOIC") + drawing(SIS, 330, 600, "XY4132", "SOIC")
        order = plain("Order: XY4131ES XY4132ES")
        return _reg(TOP + NOTE + page, order, names=names, part=part)
    for pin in ("ADJ", "FB", "VFB", "VADJ", "SET", "FEEDBACK", "ADJUST", "FB/ADJ", "ADJ/BYP", "FB1", "V_FB"):
        assert out(pin, "XY4131ES-3.3") != "agreed", pin
    for part in ("XY4131-3.3-TR", "XY4131-5"):
        assert out("REF", part) == "agreed" and out("FB", part) != "agreed", part
    assert out("FB", "XY4131ES") == "agreed" and out("RESET", "XY4131ES-3.3") == "agreed"
    assert out("FB", "XY4131-3.3", "XY4131-3.3") == "agreed"                       # its caption names this very part
    assert DC._fixed("XY4131ES33") and DC._fixed("XY4131-3V3") and not DC._fixed("XY4131ES5-BYP#TRPBF")
    for pin in ("~{FB}", "VFB2", "V_{FB}", "VOSET", "F/B", "SENSE/FB", "TRIM"):
        assert DC._sets_voltage(pin), pin
    for pin in ("RESET", "OFFSET", "OFF/BYP", "OFF_BYP", "SENSE", "REF", "BYP"):
        assert not DC._sets_voltage(pin), pin


@no_scan
def test_what_a_level_does_is_read_with_the_name_before_it():
    low = lambda say, name="EN": PS.low_unmarked(b"", list(zip("12345678", [name if n == "EN" else n for n in REG])), [f"3 {name} {say}"])
    for say in ("Enable input. Logic low turns on the regulator.", "Enable input. Low = on.", "Enable input. Drive below 0.4 V to enable.",
                "Enable input. Pull to GND to turn on the output.", "Enable input. A logic high turns the regulator off.", "Enable. Shuts down when high.",
                "Enable input. Has a pull-up. Low enables the switch.", "Enable input. Logic low turns on the switch\n4 ILIM Current limit. 5 PG Flag."):
        assert low(say) == ["pin 3 EN"], say
    for say in ("Enable input.", "Enable. Logic high turns on the regulator, low turns it off.", "Enable. Drive below 0.4 V to turn off and above 1.5 V to turn on.",
                "Enable. Connect to ground to disable.", "Enable. ILIM Current limit. Tie to ground to select 1 A.", "Enable. Below 135 \u00b0C the output turns on."):
        assert low(say) == [], say
    assert low("Shutdown. Pull below 0.4 V to disable.", "SHDN") and not low("Shutdown input. High shuts the device down.", "SHDN")
    first = TOP + NOTE + PAIR
    assert _reg(first + _table({"EN": "Enable input. Logic low turns it on."}), plain("Notes")) != "agreed"


@no_scan
def test_a_caption_that_is_a_piece_of_the_header_stays_a_caption():
    own, sister = ["VIN", "GND", "EN", "ILIM", "PG", "FB", "SS", "VOUT"], ["VIN", "EN", "GND", "ILIM", "FB", "PG", "SS", "VOUT"]

    def sheet(head, second):
        page = TOP + drawing(own, 120, 700, "XY4131 Regulator", "MSOP") + drawing(sister, 120, 620, second, "SOIC") + \
            drawing(sister, 330, 700, "XY4133 Regulator", "MSOP") + [("Order: XY4131ES XY4131EMS XY4132ES XY4132EMS", 60, 150)]
        over = [(head, 250, 785)] if head else []
        return pdf([over + page] + [over + [("Notes", 60, 700)]] * 3)
    for head in ("", "XY4131/XY4132/XY4133", "XY4132"):
        for second in ("XY4132", "XY4132 Regulator"):
            data = sheet(head, second)
            assert DC.own_page(data, [1], "XY4131ES", ["SOIC-8"], 8, sister) is None, (head, second)
            got = DC.own_page(data, [1], "XY4132ES", ["SOIC-8"], 8, sister)
            assert got and got.caption == "XY4132", (head, second)


@no_scan
def test_a_pdf_is_read_once_and_every_caller_has_its_own_copy():
    data = pdf([TOP + PAIR, _table()])
    for read in (PT.page_texts, PT.page_figures):
        first, plainly = read(data), read.__wrapped__(data, 80)
        assert first == plainly and first and type(first) is type(plainly)
        first.clear()
        assert read(data) == plainly and read(data) is not read(data) and read(data, 1) == read.__wrapped__(data, 1)
    assert PT.page_texts(b"no PDF") == {} and PT.page_figures(None) == [] and len(PT._READ) <= 4


@no_scan
def test_a_suffix_the_pdf_calls_reversed_never_takes_the_plain_drawing():
    def out(part, say="Notes"):
        data = pdf([TOP + SAYS + two(), LIST, [(x, 60, 700 - 14 * i) for i, x in enumerate(say.split("\n"))]])
        return PS.check_pdf(data, list(zip("12345678", POT)), pin_count=8, part=part, package=SOIC, blank=True)["status"] == "agreed"
    for say in ("-R = reversed pinout", "The R suffix has a mirrored pinout.", "Order XY4131-103E/SN-R for the reverse pin version.", "R: alternate pinout",
                "Suffix R\nReversed\npinout", "XY41XX-xxxE/SN-R: pins reversed", "Notes"):
        assert not out("XY4131-103E/SN-R", say) and out("XY4131-103E/SN", say) and out("XY4131-103E/SN-TR", say), say
    for say in ("Reversed pinout: package code SN", "SN = mirrored pin configuration", "XY4131-103E/SN has pins 5 and 6 exchanged"):
        assert not out("XY4131-103E/SN", say), say


def test_which_suffixes_a_pdf_calls_reversed():
    turned = lambda say, part: PD.turned_suffix([say], part)
    for say, part in (("-R = reversed pinout", "XY4131ESR"), ("XY4131R-xxx: pins 1 and 3 exchanged", "XY4131RES"), ("Package code LR has a mirrored pin configuration", "XY4131LR"),
                      ("Reversed pinout (R)", "XY4131-R"), ("XY4131-103E\u2013R has reversed pins", "XY4131-103E-R"), ("alternate pinout: option -A", "XY4131-A"), ("R = reverse bend leads", "XY4131-R")):
        assert turned(say, part), (say, part)
    for say, part in (("-R = reversed pinout", "XY4131-TR"), ("-R = reversed pinout", "XY4131"), ("-R = reversed pinout", "XY4131ES"), ("XY4131R-xxx: pins 1 and 3 exchanged", "XY4131-103E"),
                      ("Reverse current of pin R = 1 A, -R", "XY4131-R"), ("The current mirror pin -R", "XY4131-R"), ("Alternate pinout. -Port P", "XY4131-P")):
        assert not turned(say, part), (say, part)
