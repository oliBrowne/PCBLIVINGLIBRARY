"""The proof of a read's symbol from the PDF's own pin table: rows and marks of the table that are another package's or a sister
device's, a placeholder for numbered names, no-connect pins the maker orders grounded, a bar over part of a name. Made-up parts;
beside each case that goes through stand the wrong ones that must stay held. Runs without pytest."""
from ecadlib import datasheet as D, house_style as HS, pdf_overline as PO, pin_grid as PG, pin_sources as PS, pin_text as PT
from ecadlib.eval.score import active_low
from tests.fixtures_lite import no_scan
from tests.test_pin_sources_1209 import _pdf
from tests.test_text_1222 import _grid

SOT, SO8 = ("Package_TO_SOT_SMD:SOT-23-5", "SOT-23-5"), ("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC")
DASH = "-"


def _pins(text):
    return [(str(k), nm) for k, nm in enumerate(text.split(), 1)]


def _asked(items, read, part, package, count=None):
    pins = _pins(read) if isinstance(read, str) else read
    return PS.check_pdf(_pdf(items), pins, pin_count=count or len(pins), part=part, package=package, blank=True)["status"]


# ---- a pad row whose number stands under another package
CHARGER = [("VDD", "1", "4"), ("VDD", "2", DASH), ("VBAT", "3", "3"), ("STAT", "4", "1"), ("VSS", "5", "2"), ("PROG", "6", "5"),
           ("EP", "7", DASH)]


def _charger(second="SOT-23-5", pad=DASH):
    rows = [(n, a, pad if n == "EP" else b, "Text about the pin") for n, a, b in CHARGER]
    return [(60, 714, 10, "Table 3-1. Pin Functions")] + _grid(("Symbol", "DFN", second, "Function"), rows, (80, 60, 80, 250))


@no_scan
def test_the_other_packages_pad_row_is_no_pad_of_a_sot23():
    read = "STAT VSS VBAT VDD PROG"
    assert _asked(_charger(), read, "XY7383T-OT", SOT) == "agreed"
    assert _asked(_charger(), "STAT VSS VDD VBAT PROG", "XY7383T-OT", SOT) != "agreed"           # two pins exchanged
    ruled = lambda items, package=SOT: (PG.check(_pdf(items), _pins(read), "XY7383T-OT", package, True, 5) or {}).get("status")
    assert ruled(_charger()) == "agreed" and ruled(_charger(pad="6")) != "agreed"                # its own pad, numbered
    assert ruled(_charger("MSOP"), ("Package_SO:MSOP-8", "8-MSOP")) != "agreed"                   # a body that is made with pads too


# ---- the rows of the sister devices, their dash lost by the line reader
AMPS = [("NC", "1, 5, 8", DASH, DASH, "8, 9"), ("-In", "2", DASH, DASH, DASH), ("+In", "3", DASH, DASH, DASH), ("V-", "4", "4", "11", "13"),
        ("Output", "6", DASH, DASH, DASH), ("V+", "7", "8", "4", "4"), ("Out A", DASH, "1", "1", "1"), ("-In A", DASH, "2", "2", "2"),
        ("+In A", DASH, "3", "3", "3"), ("+In B", DASH, "5", "5", "5"), ("-In B", DASH, "6", "6", "6"), ("Out B", DASH, "7", "7", "7"),
        ("Out C", DASH, DASH, "8", "10"), ("-In C", DASH, DASH, "9", "11")]


def _amps(rows=AMPS, heads=("XYA350 NO.", "XYA2350 NO.", "XYA4350 NO.", "XYQ4350 NO.")):
    return [(60, 714, 10, "Pin Functions")] + _grid(("NAME", *heads, "DESCRIPTION"), [(*r, "Text about it") for r in rows], (60, 80, 80, 80, 80, 120)) \
        + [(60, 60, 9, "XYA350UA ordering number")]


@no_scan
def test_rows_of_sister_devices_are_no_objection_to_a_no_connect_pin():
    """The line reader reads 'Out A - 1 1 1' as pin 1 of the first column, and objects to the symbol's NC there (OPA350)."""
    read, objection = "NC -In +In V- NC Output V+ NC", [("1", "Out A -")]

    def said(items=_amps(), rows=objection, part="XYA350UA", pins=read):
        v = {"status": "disagreed", "page": 1, "rows": rows, "why": "page 1's table names pin 1"}
        return PT.by_lines(_pdf(items), v, _pins(pins), part, SO8, True, 8)["status"]
    assert said() == "agreed"
    assert said(rows=[("1", "Out A -"), ("5", "Trim")]) == "disagreed"                            # a row the ruled table has not
    assert said(rows=[("8", "Out A -")]) == "disagreed"                                           # not that row's number
    assert said(rows=[("6", "Output")]) == "disagreed"                                            # this column's own row
    assert said(part="XYA2350UA") == "disagreed"                                                  # the sister's own part
    assert said(pins="NC -In +In V- NC NC V+ Output") == "disagreed"
    assert said(_amps([("NC", "5, 8", DASH, DASH, "8, 9"), ("Trim", "1", DASH, DASH, DASH)] + AMPS[1:])) == "disagreed"
    assert said(_amps([r if r[0] != "Out A" else ("Out A", "", "1", "1", "1") for r in AMPS])) == "disagreed"      # no dash printed
    assert said(_amps(heads=("Low NO.", "Mid NO.", "High NO.", "Top NO."))) == "disagreed"         # columns that name no device


# ---- a barred name that is the sister device's own row
SWITCH = [("~EN", "4", DASH), ("EN", DASH, "4"), ("GND", "2", "2"), ("IN", "5", "5"), ("OC", "3", "3"), ("OUT", "1", "1")]


def _switch(rows=SWITCH, heads=("XYS2041B NO.", "XYS2051B NO.")):
    return [(60, 714, 10, "Pin Functions")] + _grid(("NAME", *heads, "DESCRIPTION"), [(*r, "Text about it") for r in rows], (60, 100, 100, 200)) \
        + [(60, 60, 9, "XYS2051BDBVR XYS2041BDBVR")]


@no_scan
def test_a_bar_that_is_the_sister_devices_row():
    read = "OUT GND OC EN IN"
    assert _asked(_switch(), read, "XYS2051BDBVR", SOT) == "agreed"
    assert _asked(_switch(), read, "XYS2041BDBVR", SOT) != "agreed"                              # its enable is the barred one
    assert _asked(_switch(), "OUT GND OC ~{EN} IN", "XYS2051BDBVR", SOT) != "agreed"
    for k, row in ((0, ("~EN", "4", "")), (0, ("~EN", "3", DASH))):    # no dash printed; another pin of theirs
        rows = [*SWITCH]
        rows[k] = row
        assert _asked(_switch(rows), read, "XYS2051BDBVR", SOT) != "agreed", row
    assert _asked(_switch([("~IN", DASH, DASH), *SWITCH]), read, "XYS2051BDBVR", SOT) != "agreed"   # a bar on another name
    assert _asked(_switch(heads=("Fast NO.", "Slow NO.")), read, "XYS2051BDBVR", SOT) != "agreed"


# ---- 'IOx | 3, 5': the names stand in the drawing captioned for this package
def _drawing(x, top, caption, count, left, right, under=False):
    """One pinout drawing: its caption (three lines) over it, or under it."""
    high = 16 * max(len(left), len(right))
    at = top - high - 14 if under else top
    items = [(x - 2.4 * len(t), at - 11 * k, 9, t) for k, t in enumerate((caption, f"{count}-Pin Body", "Top View"))]
    y = top if under else top - 42
    for k, (n, nm) in enumerate(left):
        items += [(x - 60, y - 16 * k, 8, nm), (x - 20, y - 16 * k, 8, str(n))]
    for k, (n, nm) in enumerate(right):
        items += [(x + 14, y - 16 * k, 8, str(n)), (x + 40, y - 16 * k, 8, nm)]
    return items


DRL = ([(1, "VCC"), (2, "NC"), (3, "IO1")], [(5, "IO2"), (4, "GND")])
DZD = ([(1, "GND"), (2, "IO1")], [(4, "VCC"), (3, "IO2")])
DRY = ([(1, "VCC"), (2, "NC"), (3, "IO1")], [(6, "IO2"), (5, "NC"), (4, "GND")])
ESD = ("Package_TO_SOT_SMD:SOT-553", "SOT-553")


def _esd(own=DRL, under=False, caption="DRL Package", others=True):
    items = _drawing(150, 780, caption, 5, *own, under=under)
    items += _drawing(420, 780, "DZD Package", 4, *DZD, under=under) + _drawing(150, 660, "DRY Package", 6, *DRY, under=under) if others else []
    rows = [("GND", "4", "4", "1", "Ground"), ("IOx", "3, 6", "3, 5", "2, 3", "Channel"), ("NC", "2, 5", "2", DASH, "No connection"),
            ("VCC", "1", "1", "4", "Supply")]
    return items + [(200, 514, 10, "Pin Functions")] + _grid(("NAME", "DRY NO.", "DRL NO.", "DZD NO.", "DESCRIPTION"), rows, (80, 60, 60, 60, 200), top=500)


@no_scan
def test_a_placeholder_is_told_by_the_drawing_captioned_for_this_package():
    read, part = "VCC NC IO1 GND IO2", "XYD2E001DRLR"
    assert _asked(_esd(), read, part, ESD) == "agreed"
    assert _asked(_esd(), "VCC NC IO2 GND IO1", part, ESD) != "agreed"                            # exchanged (as DZD numbers them)
    assert _asked(_esd(), "VCC NC IO3 GND IO4", part, ESD) != "agreed"
    turned = ([(1, "VCC"), (2, "NC"), (3, "IO2")], [(5, "IO1"), (4, "GND")])
    assert _asked(_esd(own=turned), read, part, ESD) != "agreed"                                  # the drawing says otherwise
    assert _asked(_esd(under=True), read, part, ESD) != "agreed"                                  # captions under the drawings: whose is whose
    assert _asked(_esd(caption="DCK Package"), read, part, ESD) != "agreed"                       # no drawing of this package
    assert _asked(_esd(own=([(1, "VCC"), (2, "NC")], [(5, "IO2"), (4, "GND")])), read, part, ESD) != "agreed"       # pin 3 not drawn
    far = [i for i in _esd() if i[-1] != "DRL Package"]
    assert _asked(far, read, part, ESD) != "agreed"


# ---- a no-connect pin the maker orders grounded
def _clock(said="No Connection. Must be connected to ground.", nc="N.C.", ground="GND"):
    rows = [("1", "OSC", "Output"), ("2", "VCC", "Supply"), ("3-5", nc, said), ("6", ground, "Ground"), ("7", "SDA", "Data"), ("8", "SCL", "Clock")]
    return [(60, 714, 10, "Pin Description")] + _grid(("PIN", "NAME", "FUNCTION"), rows, (60, 80, 300))


@no_scan
def test_no_connect_pins_the_maker_orders_grounded_are_named_so():
    plain = "OSC VCC N.C. N.C. N.C. GND SDA SCL"
    tied = "OSC VCC GND/N.C. GND/N.C. GND/N.C. GND SDA SCL"
    assert PT.nc_orders(_pdf(_clock()), _pins(plain)) == {n: "GND/N.C." for n in "345"}
    assert _asked(_clock(), tied, "XYT3231", SO8) == "agreed"
    assert _asked(_clock(), plain, "XYT3231", SO8) != "agreed"                                    # a symbol that does not say it
    for said in ("No Connection.", "No Connection. Must be connected to ground or left open.", "Must be connected to VCC.",
                 "No Connection. May be connected to ground.", "Must not be connected to ground."):
        assert not PT.nc_orders(_pdf(_clock(said)), _pins(plain)), said
        assert _asked(_clock(said), tied, "XYT3231", SO8) != "agreed", said
    two = plain.replace("OSC", "AGND")
    assert not PT.nc_orders(_pdf(_clock()), _pins(two))                                           # which ground is not said
    vss = plain.replace("GND", "VSS")                                                             # a VSS may be a negative supply
    assert not PT.nc_orders(_pdf(_clock(ground="VSS")), _pins(vss))
    assert PT.nc_orders(_pdf(_clock("Must be connected to VSS.", ground="VSS")), _pins(vss)) == {n: "VSS/N.C." for n in "345"}
    assert _asked(_clock(ground="VSS"), vss.replace("N.C.", "VSS/N.C."), "XYT3231", SO8) != "agreed"
    assert "8" not in PT.nc_orders(_pdf(_clock()), _pins(plain.replace("SCL", "N.C.")))           # a pin the table names


@no_scan
def test_a_name_printed_with_a_ground_in_it_is_compared_as_printed():
    pins = _pins("OSC VCC GND/NC GND/NC GND/NC GND SDA SCL")
    assert PT.carried_orders(_pdf(_clock("Internal ground", nc="GND/NC")), pins) == (pins, frozenset())


# ---- a bar over a name's main letters only, and the page that prints the whole part number
def test_a_bar_over_the_first_letters_of_a_name_marks_the_name():
    assert HS.pin_low("~{PB}OUT") == ("PBOUT", "overbar") and active_low("~{VCC}LO")
    for name in ("~{RESET}/PB5", "~{R}W", "R/~{W}", "PB~{OUT}", "~{CS} A0", "PBOUT"):
        assert not active_low(name), name
    from ecadlib import crosscheck as CC
    for name in ("~{RD}WR", "~{INT}SQW", "~{RST}EN"):                               # two functions, one of them barred
        whole = name.replace("~{", "").replace("}", "")
        assert HS.pin_low(name) == (name, None) and HS.convert_pin(name, "overbar") == name, name
        for other in (whole, whole + "_N", "~{" + whole + "}", "/" + whole, whole + "#"):
            assert not CC.names_agree(name, other) and not CC.names_agree(other, name), (name, other)
            assert CC.compare_pins([("1", name), ("2", "GND")], [("1", other), ("2", "GND")]), (name, other)
        assert CC.names_agree(name, name.lower()) and not CC.compare_pins([("1", name)], [("1", name)])
    assert CC.names_agree("~{PB}OUT", "~{PBOUT}") and CC.names_agree("~{INT}1", "INT1_N") and not CC.names_agree("PB~{OUT}", "PBOUT")
    assert CC.names_agree("I\\N\\T\\SQW", "~{INT}SQW") and not CC.names_agree("I\\N\\T\\SQW", "INTSQW")
    pins = [{"num": "7", "name": "~{VCC}LO"}, {"num": "8", "name": "PBOUT"}]
    got = PO.mark(pins, {}, {"7": True, "8": True})[0]
    assert [p["name"] for p in got] == ["~{VCC}LO", "~{PBOUT}"]


@no_scan
def test_a_cut_takes_the_page_that_prints_the_whole_part_number():
    texts = ["Pin configuration", "Pin functions"] + ["Curves"] * 9 + ["XYS6601AQ2BDM6F EN 3.30"] + ["Curves"] * 3
    data = _pdf(*[[(60, 700, 10, t)] for t in texts])
    sent = lambda part: D.prepare(data, None, 5, 100, part=part)[1]
    assert 12 not in sent(None) and sent("XYS6601AQ2BDM6F") == sorted(sent(None) + [12])
    assert sent("XYS6601") == sent("XYS6601BS2BDM6F") == sent(None)                              # a short number; one not printed
    many = _pdf(*[[(60, 700, 10, t + (" XYS6601AQ2BDM6F" if t == "Curves" else ""))] for t in texts])
    assert D.prepare(many, None, 5, 100, part="XYS6601AQ2BDM6F")[1] == D.prepare(many, None, 5, 100)[1]
