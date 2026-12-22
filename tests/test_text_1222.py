"""Pin tables read by their ruled lines (ecadlib.pin_grid), 2026-12-22: a name or a list of numbers that wraps inside
its cell, a column per package, a table over several pages, the exposed pad tied to a net. Every reading here has its
wrong twins: swapped pins, a lost or added bar, the other package's column, a pad the symbol leaves out. The parts are
made up."""
from ecadlib import pin_grid as G
from ecadlib import pin_text as PT
from tests.test_pin_sources_1209 import _has_pdfium, _pdf

SIZE, LINE = 9, 12


def _grid(heads, rows, widths, top=700, left=60, before=()):
    """The items of one ruled table: a cell is a text ('\\n' starts a new line in it, '~' before a word draws a bar over
    it); a row's height follows its tallest cell. before: rows under the heading that run across the whole table."""
    items, xs = [], [left]
    for w in widths:
        xs.append(xs[-1] + w)
    y = top
    items.append(("bar", xs[0], xs[-1], y))
    for row in [list(heads)] + [[b] for b in before] + [list(r) for r in rows]:
        high = LINE * max(str(c).count("\n") + 1 for c in row) + 4
        for k, cell in enumerate(row):
            for j, text in enumerate(str(cell).split("\n")):
                at = y - LINE * (j + 1) + 1
                x = xs[k] + 4
                for word in text.split(" "):
                    if word.startswith("~"):
                        word = word[1:]
                        items.append(("bar", x, x + 0.6 * SIZE * len(word), at + SIZE * 0.85))
                    items.append((x, at, SIZE, word.replace("(", "\\(").replace(")", "\\)")))
                    x += 0.68 * SIZE * len(word) + 4
        for x in ((xs[0], xs[-1]) if len(row) == 1 else xs):
            items.append(("vbar", x, y - high, y))
        y -= high
        items.append(("bar", xs[0], xs[-1], y))
    return items


def _status(pins, *pages, **kw):
    v = G.check(_pdf(*pages), pins, **kw)
    return v["status"] if v else None


def _swap(pins, a, b):
    names = dict(pins)
    names[a], names[b] = names[b], names[a]
    return [(n, names[n]) for n, _ in pins]


def _rename(pins, n, name):
    return [(k, name if k == n else nm) for k, nm in pins]


WIDE = (80, 60, 60, 220)
PINS = [("1", "VIN"), ("2", "VIN"), ("3", "GND"), ("4", "EN"), ("5", "GND"), ("6", "FB"), ("7", "OUT_SENSE"), ("8", "OUT")]
ROWS = [("VIN", "1,\n2", "Supply"), ("GND", "3, 5", "Ground"), ("EN", "4", "Enable"), ("FB", "6", "Feedback"),
        ("OUT_\nSENSE", "7", "Sense"), ("OUT", "8", "Output")]


def _simple(rows=ROWS, heads=("NAME", "PIN NO.", "DESCRIPTION"), **kw):
    return _grid(heads, rows, (80, 60, 350), **kw)


def test_a_list_and_a_name_that_wrap_in_their_cells():
    if not _has_pdfium():
        return
    page = _simple()
    assert _status(PINS, page) == "agreed"
    for wrong in (_swap(PINS, "4", "6"), _swap(PINS, "7", "8"), _swap(PINS, "2", "3"), _rename(PINS, "4", "~{EN}"),
                  _rename(PINS, "6", "NC"), PINS[:-1], PINS + [("9", "GND")], [(str(9 - int(n)), nm) for n, nm in PINS]):
        assert _status(wrong, page) != "agreed", wrong


def test_a_bar_in_the_table_is_compared():
    if not _has_pdfium():
        return
    page = _simple([(r[0].replace("EN", "~EN") if r[0] == "EN" else r[0], *r[1:]) for r in ROWS])
    assert _status(_rename(PINS, "4", "~{EN}"), page) == "agreed"
    v = G.check(_pdf(page), PINS)
    assert v["status"] == "unchecked" and v["doubt"] and "active low" in v["why"], v
    assert _status(_rename(_rename(PINS, "4", "~{EN}"), "6", "~{FB}"), page) != "agreed"


TWO = [("VIN", "1", "3", "Supply"), ("GND", "2", "4", "Ground"), ("EN", "3", "5", "Enable"), ("FB", "4", "6", "Feedback"),
       ("SW", "5", "1", "Switch"), ("BST", "6", "2", "Boost")]
SOIC = [(r[1], r[0]) for r in TWO]
QFN = [(r[2], r[0]) for r in TWO]


def test_the_column_of_this_parts_package_only():
    if not _has_pdfium():
        return
    page = _grid(("NAME", "PIN #\n(HTSSOP)", "PIN #\n(QFN)", "DESCRIPTION"), TWO, WIDE)
    ts, qfn = ("HTSSOP-6-1EP_4.4x5mm_P0.65mm",), ("QFN-6_3x3mm",)
    assert _status(SOIC, page, package=ts) == "agreed" and _status(QFN, page, package=qfn) == "agreed"
    assert _status(QFN, page, package=ts) != "agreed" and _status(SOIC, page, package=qfn) != "agreed"
    assert _status(SOIC, page) != "agreed"             # no package known: which column is not told
    assert _status(SOIC, page, package=("SOT-23-6",)) != "agreed"      # neither column is its package's


def test_the_column_of_this_device_only():
    if not _has_pdfium():
        return
    page = _grid(("NAME", "PIN NO.\nABC1234", "PIN NO.\nABC1235", "DESCRIPTION"), TWO, WIDE)
    assert _status(SOIC, page, part="ABC1234DR", package=("SOIC-6",)) == "agreed"
    assert _status(QFN, page, part="ABC1234DR", package=("SOIC-6",)) != "agreed"
    assert _status(SOIC, page, part="ABC1239DR", package=("SOIC-6",)) != "agreed"


SOT = [("VIN", "1", "8", "Supply"), ("GND", "2", "6, 7", "Ground"), ("EN", "3", "5", "Enable"),
       ("NC", "-", "2, 3, 4", "No connect"), ("VOUT", "5", "1", "Output")]
SOT5 = [("1", "VIN"), ("2", "GND"), ("3", "EN"), ("4", "NC"), ("5", "VOUT")]


def test_a_no_connect_with_a_dash_in_the_packages_own_column():
    if not _has_pdfium():
        return
    page = _grid(("NAME", "PIN NO.\nSOT25", "PIN NO.\nSO-8", "DESCRIPTION"), SOT, WIDE)
    drawn, kw = [(300, 200, 9, "4"), (312, 200, 9, "NC")], {"package": ("SOT-23-5",)}
    assert _status(SOT5, page + drawn, **kw) == "agreed"
    assert _status(SOT5, page, **kw) != "agreed"       # nothing in the PDF prints pin 4 as a no-connect
    assert _status(_rename(SOT5, "3", "NC"), page + drawn, **kw) != "agreed"
    assert _status(SOT5, page + drawn, package=("SOIC-8",)) != "agreed"
    other = [(("ADJ" if r[0] == "NC" else r[0]), *r[1:]) for r in SOT]        # the row with the dash is a real pin
    page = _grid(("NAME", "PIN NO.\nSOT25", "PIN NO.\nSO-8", "DESCRIPTION"), other, WIDE)
    assert _status(SOT5, page + drawn, **kw) != "agreed"


FUNCTIONS = [("DEC", "1", "Supply"), ("P0.00\nXL1", "2", "Port"), ("P0.01\nXL2", "3", "Port"), ("P0.02\nTRACE[0]", "4", "Port"),
             ("P0.03", "5", "Port"), ("P0.04\nnRESET", "6", "Port"), ("VSS", "7", "Ground"), ("VDD", "8", "Supply")]
MCU = [("1", "DEC"), ("2", "P0.00/XL1"), ("3", "P0.01/XL2"), ("4", "P0.02"), ("5", "P0.03"), ("6", "P0.04/~{RESET}"),
       ("7", "VSS"), ("8", "VDD")]


def test_a_table_over_two_pages_with_a_line_under_the_first_heading():
    if not _has_pdfium():
        return
    pages = (_simple(FUNCTIONS[:4], ("NAME", "PIN", "TEXT"), before=("Left side of chip",)),
             _simple(FUNCTIONS[4:], ("NAME", "PIN", "TEXT")))
    assert _status(MCU, *pages, blank=False) == "agreed"
    assert G.check(_pdf(*pages), MCU, blank=False)["pages"] == [1, 2]
    for wrong in (_swap(MCU, "2", "3"), _swap(MCU, "4", "5"), _rename(MCU, "6", "P0.04/RESET"), _rename(MCU, "6", "P0.04"),
                  _rename(MCU, "4", "TRACE[0]"), _rename(MCU, "3", "P0.01/XL1")):
        assert _status(wrong, *pages, blank=False) != "agreed", wrong
    assert _status(MCU, *pages) != "agreed"            # a read (not a library symbol) names every function
    assert _status(MCU, pages[0], blank=False) != "agreed"


def test_part_of_a_wrapped_name_beside_the_same_name():
    if not _has_pdfium():
        return
    rows = [("VDD\nIO", "1", "IO supply"), ("VDD", "2", "Supply"), ("GND", "3", "Ground"), ("EN", "4", "Enable")]
    pins = [("1", "VDD"), ("2", "VDD"), ("3", "GND"), ("4", "EN")]
    assert _status(pins, _simple(rows), blank=False) != "agreed"
    assert _status(_rename(pins, "1", "VDDIO"), _simple(rows), blank=False) == "agreed"


PAD = [("BS", "1", "Boost"), ("IN", "2", "Supply"), ("SW", "3", "Switch"), ("GND", "4", "Ground (Connect the exposed pad to Pin 4)."),
       ("FB", "5", "Feedback"), ("EN", "6", "Enable")]
PADDED = [("1", "BS"), ("2", "IN"), ("3", "SW"), ("4", "GND"), ("5", "FB"), ("6", "EN"), ("7", "GND")]


def test_a_pad_tied_to_a_numbered_pin():
    if not _has_pdfium():
        return
    page = _simple(PAD)
    assert _status(PADDED, page) == "agreed"
    v = PT.check_pdf(_pdf(page), PADDED)               # the line reader sees GND at 4 only: 'other numbers'
    assert v["status"] == "agreed", v
    assert _status(PADDED[:-1], page) != "agreed"      # the row says there is a pad
    for wrong in (_rename(PADDED, "7", "~{GND}"), _rename(PADDED, "7", "SW"), _rename(PADDED, "7", "IN"), _swap(PADDED, "3", "4"), _swap(PADDED, "5", "6")):
        assert _status(wrong, page) != "agreed", wrong
        assert PT.check_pdf(_pdf(page), wrong)["status"] != "agreed", wrong
    for said in ("Ground", "Ground. Do not connect the exposed pad to Pin 4.", "Ground. Connect the exposed pad to copper."):
        page = _simple([(r[0], r[1], said if r[0] == "GND" else r[2]) for r in PAD])
        assert _status(PADDED, page) != "agreed", said


def test_a_printed_pad_the_symbol_has_no_pin_for():
    if not _has_pdfium():
        return
    page = _simple(PAD[:3] + [("GND", "4", "Ground")] + PAD[4:] + [("PowerPAD", "-", "Connect to GND")])
    assert _status(PADDED[:-1], page) != "agreed"
    assert _status(PADDED, page) == "agreed"
    assert _status(_rename(PADDED, "7", "SW"), page) != "agreed"


def test_a_tab_that_is_a_numbered_pins_net():
    if not _has_pdfium():
        return
    rows = [("S", "1, 2, 3", "source"), ("G", "4", "gate"), ("D", "mb", "mounting base; connected to drain")]
    pins = [("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D")]
    page = _simple(rows, ("Symbol", "Pin", "Description"))
    assert _status(pins, page) == "agreed"
    for wrong in (_swap(pins, "4", "5"), _swap(pins, "3", "4"), _rename(pins, "5", "S"), pins[:-1]):
        assert _status(wrong, page) != "agreed", wrong


def test_a_range_of_names_needs_each_name_beside_its_number():
    if not _has_pdfium():
        return
    rows = [("VCC", "1", "Supply"), ("DIG0-DIG3", "2, 3, 5, 6", "Digits"), ("GND", "4", "Ground")]
    rising = [("1", "VCC"), ("2", "DIG0"), ("3", "DIG1"), ("4", "GND"), ("5", "DIG2"), ("6", "DIG3")]
    page = _simple(rows)
    assert _status(rising, page) != "agreed"           # the drawing may well number them in another order
    draw = lambda pins: [it for k, (n, nm) in enumerate(pins) for it in ((300, 300 - 14 * k, 9, n), (315, 300 - 14 * k, 9, nm))]
    assert _status(rising, page + draw(rising)) == "agreed"
    other = _swap(rising, "3", "5")
    assert _status(other, page + draw(rising)) != "agreed" and _status(rising, page + draw(other)) != "agreed"


def test_a_reserved_pin_is_not_a_no_connect():
    if not _has_pdfium():
        return
    rows = ROWS[:3] + [("RESERVED", "6", "Factory use"), ("NC", "7", "No connection"), ROWS[-1]]
    pins = _rename(_rename(PINS, "6", "RESERVED"), "7", "NC")
    assert _status(pins, _simple(rows)) == "agreed"
    assert _status(_swap(pins, "6", "7"), _simple(rows)) != "agreed"
    tied = rows[:4] + [("NC", "7", "Must be connected to ground"), ROWS[-1]]
    assert _status(pins, _simple(tied)) != "agreed"


def test_another_whole_table_that_differs_is_a_doubt():
    if not _has_pdfium():
        return
    other = [("FB", "4", "Feedback") if r[0] == "EN" else ("EN", "6", "Enable") if r[0] == "FB" else r for r in ROWS]
    v = G.check(_pdf(_simple(), _simple(other)), PINS)
    assert v["status"] == "unchecked" and v["doubt"], v
    assert _status(PINS, _simple(ROWS + [("EN", "8", "Again")])) != "agreed"     # two rows claim pin 8


def test_the_packages_pin_count_must_fit():
    if not _has_pdfium():
        return
    assert _status(PINS, _simple(), pin_count=8) == "agreed" and _status(PINS, _simple(), pin_count=16) != "agreed"


def test_a_signed_rails_other_spelling():
    if not _has_pdfium():
        return
    rows = [("V+", "1", "Pump"), ("V-", "2", "Pump"), ("VCC", "3", "Supply"), ("GND", "4", "Ground"), ("T1IN", "5", "In")]
    pins = [("1", "VS+"), ("2", "VS-"), ("3", "VCC"), ("4", "GND"), ("5", "T1IN")]
    assert _status(pins, _simple(rows)) == "agreed"
    assert _status(_swap(pins, "1", "2"), _simple(rows)) != "agreed" and _status(_swap(pins, "1", "3"), _simple(rows)) != "agreed"


def test_a_range_whose_drawing_has_another_order():
    table = "Pin Description\nVCC 1 Supply\nDIG0-DIG3 2,3,5,6 Digit lines\nGND 4 Ground\n"
    rising = [("1", "VCC"), ("2", "DIG0"), ("3", "DIG1"), ("4", "GND"), ("5", "DIG2"), ("6", "DIG3")]
    assert PT.check({2: table}, rising)["status"] == "agreed"
    right = "VCC 1 6 DIG3\nDIG0 2 5 DIG2\nDIG1 3 4 GND\n"
    assert PT.check({1: right, 2: table}, rising)["status"] == "agreed"
    for drawing in ("VCC 1 6 DIG1\nDIG0 2 5 DIG3\nDIG2 3 4 GND\n", "VCC 1 6 DIG 1\nDIG 0 2 5 DIG 3\nDIG 2 3 4 GND\n"):
        v = PT.check({1: drawing, 2: table}, rising)
        assert v["status"] == "unchecked" and v["doubt"] and "range" in v["why"], v


def test_a_pad_sentence_that_is_another_packages():
    if not _has_pdfium():
        return
    rows = [("VOUT", "5", "4", "Output"), ("NC", "4", "5, 6", "No connection"), ("EN", "3", "1", "Enable"), ("VIN", "1", "3", "Supply"),
            ("GND", "2", "2", "Ground. The exposed pad must be soldered to GND.")]
    page = _grid(("NAME", "PIN NO.\nSOT-23-5", "PIN NO.\nWDFN-6", "DESCRIPTION"), rows, (80, 60, 60, 300))
    wdfn = [("1", "EN"), ("2", "GND"), ("3", "VIN"), ("4", "VOUT"), ("5", "NC"), ("6", "NC")]
    assert _status(SOT5, page, package=("SOT-23-5",)) == "agreed"      # a package that is never made with a pad
    assert _status(wdfn, page, package=("WDFN-6-1EP_2x2mm",)) != "agreed"      # its pad is missing from the symbol
    assert _status(wdfn + [("7", "GND")], page, package=("WDFN-6-1EP_2x2mm",)) == "agreed"


FLASH = [("1", "~{CS}"), ("2", "DO/IO_{1}"), ("3", "~{WP}/IO_{2}"), ("4", "GND"), ("5", "DI/IO_{0}"), ("6", "CLK"),
         ("7", "~{HOLD}/~{RESET}/IO_{3}"), ("8", "VCC")]
FLASH_ROWS = [("1", "/CS", "Select"), ("2", "DO (IO1)", "Data"), ("3", "/WP (IO2)", "Protect"), ("4", "GND", "Ground"),
              ("5", "DI (IO0)", "Data"), ("6", "CLK", "Clock"), ("7", "/HOLD or\n/RESET (IO3)", "Hold"), ("8", "VCC", "Supply")]


def test_a_second_function_in_brackets_or_behind_or():
    if not _has_pdfium():
        return
    page = _grid(("PIN NO.", "PIN NAME", "FUNCTION"), FLASH_ROWS, (60, 130, 200))
    assert _status(FLASH, page) == "agreed"
    for n, name in (("2", "DO/IO_{2}"), ("3", "WP/IO_{2}"), ("3", "~{WP}/~{IO2}"), ("5", "~{DI}/IO_{0}"),
                    ("7", "~{HOLD}/RESET/IO_{3}"), ("7", "HOLD/~{RESET}/IO_{3}"), ("7", "~{HOLD}/IO_{3}")):
        assert _status(_rename(FLASH, n, name), page) != "agreed", name
    for a, b in (("2", "5"), ("3", "7"), ("1", "6")):
        assert _status(_swap(FLASH, a, b), page) != "agreed"
