"""Second review of the pin-table readers (2026-12-22): which column, which row, which drawing is this part's. Every page is
SYNTHETIC; each test holds the wrong read the reviewer planted and the right one beside it. Runs without pytest."""
from ecadlib import librarian as L, pin_grid as PG, pin_sources as PS, pin_text as PT
from tests.fixtures_lite import lite
from tests.test_audit_pins_1222 import _page
from tests.test_pin_sources_1209 import _pdf
from tests.test_text_1222 import _grid

WIDE = (80, 90, 90, 250)


def _ask(data, pins, part=None, package=()):
    """Both ways a table confirms: a datasheet read's symbol and a library's -> their statuses."""
    return {PS.check_pdf(data, pins, pin_count=len(pins), part=part, package=package, blank=True)["status"],
            PS.check_library(data, pins, part=part, package=package)["status"]}


def _ruled(heads, rows, widths=WIDE, title=None):
    items = list(_grid(heads, rows, widths))
    return _pdf(([(60, 775, 10, title)] if title else []) + items)


RAILS = [("V+", "1", "pump"), ("VCC", "2", "supply"), ("GND", "3", "ground"), ("OUT", "4", "output"), ("VDD", "5", "logic"), ("IN", "6", "input")]


def _renamed(rows, **new):
    return [(n, new.get("p" + n, nm)) for nm, n, _ in rows]


def test_one_name_on_rows_that_print_two_names_is_refused():
    data = _ruled(("NAME", "PIN", "DESCRIPTION"), RAILS, (120, 60, 320))
    assert _ask(data, _renamed(RAILS)) == {"agreed"}
    for new in ({"p2": "V+"}, {"p1": "VCC"}, {"p2": "V+", "p5": "V+"}, {"p5": "VCC"}, {"p1": "VS", "p2": "VS", "p5": "VS"}, {"p2": "VDD"}):
        assert "agreed" not in _ask(data, _renamed(RAILS, **new)), new
    one = [r for r in RAILS if r[0] not in ("V+", "VDD")]              # a rail's other spelling, where the table has one rail
    one = [(nm, str(k), say) for k, (nm, _, say) in enumerate(one, 1)]
    assert _ask(_ruled(("NAME", "PIN", "DESCRIPTION"), one, (120, 60, 320)), _renamed(one, p1="VDD")) == {"agreed"}


NAMES = ["OUT", "GND", "IN+", "IN-", "VCC"]
FIRST, SECOND = ["2", "4", "3", "1", "5"], ["1", "2", "3", "4", "5"]
ROWS = [(n, a, b, "words here") for n, a, b in zip(NAMES, FIRST, SECOND)]


def test_the_column_that_was_read_is_not_therefore_the_parts():
    cases = [(("PIN XPS2051", "PIN XPS2051B"), "XPS2051BDR", ("SOIC-8",), True),            # the longest device name
             (("ADJ PIN", "FIXED PIN"), "XPS7333DBV", ("SOT-23-5",), False),                # nobody says which
             (("PIN D", "PIN DGK"), "XPS2051DGKR", ("VSSOP-8",), True),                      # TI's package codes
             (("PIN DSF, DRY", "PIN DBV, DCK"), "XLVC1G04DBVR", ("SOT-23-5",), True),
             (("SOIC PIN", "PIN QQZ"), "XPS321QQZR", ("MSOP-8",), False),                    # a code nobody knows
             (("8-Pin SOT-23", "5-Pin SOT-23"), "XPS321", ("SOT-23-5",), True)]              # one body, two lead counts
    for heads, part, package, named in cases:
        data = _ruled(("NAME",) + heads + ("DESCRIPTION",), ROWS, title="Pin Functions: SOIC and MSOP packages" if "QQZ" in part else None)
        read = lambda col: list(zip(col, NAMES))
        assert "agreed" not in _ask(data, read(FIRST), part, package), heads
        assert ("agreed" in _ask(data, read(SECOND), part, package)) is named, heads


def test_columns_that_are_alike_need_no_name():
    rows = [(n, a, a, "words here") for n, a in zip(NAMES, FIRST)]
    assert _ask(_ruled(("NAME", "PIN QQZ", "PIN QQY", "DESCRIPTION"), rows), list(zip(FIRST, NAMES)), "XPS1", ("SOIC-8",)) == {"agreed"}


def test_a_device_column_and_letters_the_sheet_never_explains():
    data = _ruled(("NAME", "PIN XPS2051", "PIN XPS2052", "DESCRIPTION"), ROWS)
    pins = list(zip(FIRST, NAMES))
    assert "agreed" in _ask(data, pins, "XPS2051DR", ("SOIC-8",))                  # D: this part's own package, R: the reel
    for part in ("XPS2051RT", "XPS2051CDR", "XPS2052DR"):
        assert "agreed" not in _ask(data, pins, part, ("SOIC-8",)), part


ADJ = [("1", "IN"), ("2", "GND"), ("3", "EN"), ("4", "FB"), ("5", "OUT")]
LDO = "Pin Functions\nNAME {} {}\nIN 1 1 Input\nGND 2 2 Ground\nEN 3 3 Enable\nFB 4 – Feedback\nNC – 4 Not connected\nOUT 5 5 Output"


def test_an_adjustable_symbol_is_not_confirmed_for_a_fixed_part():
    sot = ("SOT-23-5",)
    for text in (LDO.format("ADJ", "FIXED"), LDO.format("ADJ", "FIXED").replace(" –", ""), LDO.format("ADJ", "FIXED").replace("NC – 4 Not connected\n", "")):
        assert "agreed" not in _ask(_page(text), ADJ, "XPS7333DBV", sot), text
    own = LDO.format("DBV", "DRV")                                         # the header names this part's package: its column
    assert _ask(_page(own), ADJ, "XPS7301DBVR", sot) == {"agreed"}
    drawn = "\nFixed version, top view\n1IN 5 OUT\n2GND 4 NC\n3EN"
    assert "agreed" not in _ask(_page(own + drawn), ADJ, "XPS7301DBVR", sot)          # a drawing's own '4 NC' is heard


EIGHT = [("1", "OUTA"), ("2", "FBA"), ("3", "ENA"), ("4", "GND"), ("5", "ENB"), ("6", "FBB"), ("7", "OUTB"), ("8", "VCC")]


def test_a_whole_list_that_says_otherwise_is_heard_whatever_follows_it():
    table = "Pin Functions\nPIN NAME\n" + "\n".join(f"{n} {nm} Some words" for n, nm in EIGHT)
    turned = "\n".join(f"{k} {nm}" for k, nm in enumerate(["VCC"] + [nm for _, nm in EIGHT[:-1]], 1))
    for more in ("", "\n9 EPA\n10 EPB\n11 EPC", "\n9 A\n10 B\n11 C\n12 D"):
        assert "agreed" not in _ask(_page(turned + more + "\n\n" + table), EIGHT), more
    bigger = "\n".join(f"{n} {nm}" for n, nm in zip((2, 5, 7, 10, 12, 15, 17, 20), [nm for _, nm in EIGHT]))      # a 20-pin body
    assert "agreed" in _ask(_page(bigger + "\n\n" + table), EIGHT)


def test_a_drawing_that_names_the_pin_across_otherwise_is_heard():
    amp = [("1", "OUT"), ("2", "GND"), ("3", "IN+"), ("4", "IN-"), ("5", "REF"), ("6", "VS")]
    table = "Pin Functions\nPIN NAME DESCRIPTION\n" + "\n".join(f"{n} {nm} words" for n, nm in amp)
    assert _ask(_page("1OUT 6 VS\n2GND 5 REF\n3IN+ 4 IN-\n" + table), amp) == {"agreed"}
    for drawn in ("1OUT 6 VS\n2GND 5 NC\n3IN+ 4 IN-\n", "1OUT 6 VS\n2GND 5 REF\n3IN+ 4 BYP\n"):
        assert "agreed" not in _ask(_page(drawn + table), amp), drawn


def test_a_siblings_drawing_is_explained_only_in_words():
    pins = [("1", "D"), ("2", "GND"), ("3", "VCC"), ("4", "RS")]
    table = "Pin Functions\nPIN NAME DESCRIPTION\n1 D Input\n2 GND Ground\n3 VCC Supply\n4 RS XYZ230 and XYZ231: Mode select\n"
    page = lambda say: _page("1D 4 NC\n2GND 3 VCC\n" + table + say)
    assert "agreed" in _ask(page("NC XYZ232: No Connect"), pins, "XYZ230DR")
    assert "agreed" not in _ask(page("NC XYZ232: No Connect"), pins, "XYZ232DR")
    assert "agreed" not in _ask(page(""), pins, "XYZ230DR")


def test_a_paragraph_for_another_device_confirms_nothing():
    para = lambda who: _page("\n\n".join(f"{nm} (Pin {n}{who}): text about it." for n, nm in ADJ))
    assert "agreed" in _ask(para(""), ADJ, "ABC6001T")
    assert "agreed" in _ask(para(" - ABC6001"), ADJ, "ABC6001T")
    for who in (" - ABC6001U", " - ABC6002", ", ABC6001U"):
        assert "agreed" not in _ask(para(who), ADJ, "ABC6001T"), who


@lite
def test_a_guard_that_breaks_leaves_a_doubt(monkeypatch):
    data = _page("Pin Functions\nPIN NAME\n" + "\n".join(f"{n} {nm} Some words" for n, nm in ADJ))
    assert _ask(data, ADJ) == {"agreed"}
    monkeypatch.setattr(PS, "_held", lambda *a, **k: 1 / 0)
    v = PS.check_library(data, ADJ)
    assert v["status"] == "unchecked" and v["doubt"] is True


@lite
def test_a_pad_row_on_any_page_of_the_table_is_seen(monkeypatch):
    for pad_on, seen in ((5, True), (6, True), (7, True), (8, True), (9, False)):
        monkeypatch.setattr(PT, "page_texts", lambda data, limit=80, p=pad_on: {k: "EP Exposed Pad" if k == p else "x" for k in range(1, 12)})
        v = L.no_centre_pad_table({"status": "agreed", "page": 5, "pages": [5, 6, 7]}, b"%PDF")
        assert (v["status"] != "agreed") is seen, pad_on
    v = L.no_centre_pad_table({"status": "agreed", "page": 5, "where": "pin table (pages 5 and 6)"}, b"%PDF")
    assert v["status"] == "agreed"


def _columns(heads, cols):
    """A table written column by column (pypdf cannot row it): only the printed lines show its rows."""
    return _pdf([(60 + 75 * c, 700 - 14 * k, 9, t) for c, col in enumerate(cols) for k, t in enumerate((heads[c],) + tuple(col))])


@lite
def test_the_printed_lines_take_a_column_only_when_the_header_gives_it(monkeypatch):
    """With the switch on (it is off): a column of several counts only when the header says it is this part's, an empty
    cell's dash is a cell, and a plain one-column table is read."""
    assert PS.LINES_CONFIRM is False
    monkeypatch.setattr(PS, "LINES_CONFIRM", True)
    ask = lambda data, pins, *a: PS.check_pdf(data, pins, *a[:0], part="XPA6001T", package=a[0] if a else (), blank=True)["status"]
    first, second = list(zip(FIRST, NAMES)), list(zip(SECOND, NAMES))
    assert ask(_columns(("NAME", "PIN", "DESCRIPTION"), (NAMES, FIRST, ["words"] * 5)), first) == "agreed"
    two = lambda *heads: _columns(("NAME",) + heads, (NAMES, FIRST, SECOND))
    for pins in (first, second):
        assert ask(two("ADJ", "FIXED"), pins, ("SOT-23-5",)) != "agreed"
    assert ask(two("SOT-23", "SC-70"), first, ("SOT-23-5",)) == "agreed" and ask(two("SOT-23", "SC-70"), second, ("SOT-23-5",)) != "agreed"
    dashed = _columns(("NAME", "ADJ", "FIXED"), (["IN", "GND", "EN", "FB", "NC", "OUT"], ["1", "2", "3", "4", "-", "5"], ["1", "2", "3", "-", "4", "5"]))
    assert ask(dashed, ADJ, ("SOT-23-5",)) != "agreed"


def test_a_second_column_that_goes_past_the_last_pin_is_another_packages():
    """TI's logic sheets: 'D, DB, N, / NS, PW, J, / or W' and 'FK' over 14 and 20 pins, the codes on three lines."""
    pins = [("1", "1A"), ("2", "1B"), ("3", "1Y"), ("4", "GND"), ("5", "2Y"), ("6", "2B"), ("7", "2A"), ("8", "VCC")]
    rows = lambda *second: "NAME\nD, DB,\nor W\nFK\n" + "\n".join(f"{nm} {n} {o} Text" for (n, nm), o in zip(pins, second))
    v = {"column": 0, "where": "pin table"}
    assert PS._column_known(v, rows(2, 3, 4, 6, 8, 9, 10, 20), pins, "SN74HC00DR", ("SOIC-8",)) is True
    assert PS._column_known(v, rows(2, 1, 3, 4, 5, 6, 7, 8), pins, "SN74HC00DR", ("SOIC-8",)) is not True      # as many pins: whose?
    assert PS._column_known(v, rows(2, 3, 4, 6, 8, 9, 10, 20), pins, "SN74HC00DR", ()) is not True              # which package is not known
    assert PS._column_known({"column": 1, "where": "pin table"}, rows(2, 3, 4, 6, 8, 9, 10, 20),
                            [(o, nm) for (_, nm), o in zip(pins, "2 3 4 6 8 9 10 20".split())], "X", ("SOIC-8",)) is not True


def test_a_column_is_not_ours_only_because_the_others_are_longer():
    """Review 2026-12-22: the longer columns say whose the agreeing one is not; the heading must name this part's package."""
    rows = [("OUT", "4", "6"), ("GND", "2", "4"), ("IN+", "1", "3"), ("IN-", "3", "2"), ("VDD", "5", "17")]
    sot, drb = ("SOT-23-5", "SC-74A, SOT-753"), ("VSON-8", "8-VDFN Exposed Pad")

    def known(head, rows=rows, part="ABC321DBVR", package=sot):
        text = "Pin Functions\nNAME\n" + head + "\nDESCRIPTION\n" + "\n".join(f"{n} {a} {b} Text words" for n, a, b in rows)
        return PS._column_known({"column": 0, "where": "pin table"}, text, [(a, n) for n, a, _ in rows], part, package)
    assert known("DBV,\nor DRL\nD") is True
    for head in ("DCK D", "DCK\nPAGE", "DBV\nPAGE", "LP\nMP", "ABC321U ABC322", "DCK,\nor DRL\nD"):
        assert not known(head), head
    both = [("OUT", "1", "2"), ("FB", "2", "1"), ("EN", "3", "3"), ("GND", "4", "4, 9"), ("SS", "5", "6"), ("PG", "6", "5"),
            ("BST", "7", "8"), ("VIN", "8", "7")]
    assert not known("D\nDRB", both, "TPS5430DRBR", drb)       # (its own column has the exposed pad's 9)
