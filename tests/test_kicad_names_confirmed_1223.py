"""A KiCad symbol matched by name + ordering suffix is confirmed by the maker's PDF in four more forms (2026-12-23): a
table printed in halves side by side, a bar printed as a small n, a name whose first letter pypdf puts on another line,
the page of another die of the family left out; and a symbol with KiCad's own words for the maker's names takes the
maker's (ecadlib.maker_names). Each has its wrong twins, which stay held. The parts are made up.
Plain functions: python3 -m tests.run_all test_kicad_names_confirmed_1223"""
from pathlib import Path

from ecadlib import altium_lib as AL, librarian as L, maker_names as MN, pin_drawing as PD, pin_grid as PG, pin_text as PT
from tests.fixtures_lite import lite, no_scan
from tests.test_pin_sources_1209 import _pdf
from tests.test_text_1222 import _grid, _rename, _swap

# ---------------------------------------------------------------- a table in two halves
HALF = [("VDD", "~{RST}"), ("LED/~{MODE}", "SDA"), ("GND", "SCL"), ("RXD", "OUT")]
TWO = [(str(i + 1), a) for i, (a, _) in enumerate(HALF)] + [(str(i + 5), b) for i, (_, b) in enumerate(HALF)]
NUMS = ("Pin NUM", "Pin Name", "Pin NUM", "Pin Name")
SMALL_N = {"~{RST}": "nRST", "LED/~{MODE}": "LED/nMODE"}


def _halves(rows=None, heads=NUMS, widths=(60, 90, 60, 90)):
    rows = rows or [(str(i + 1), SMALL_N.get(a, a), str(i + 5), SMALL_N.get(b, b)) for i, (a, b) in enumerate(HALF)]
    return _pdf(_grid(heads, rows, widths))


def _said(pins, data):
    return (PG.check(data, pins, part="XY1234-QF", package=["SOIC-8"]) or {}).get("status")


@no_scan
def test_a_table_in_two_halves_is_one_table():
    data = _halves()
    assert _said(TWO, data) == "agreed"
    for wrong in (_swap(TWO, "1", "5"), _swap(TWO, "6", "7"), _swap(TWO, "4", "8"), [(str(9 - int(n)), nm) for n, nm in TWO],
                  [(str((int(n) + 3) % 8 + 1), nm) for n, nm in TWO], TWO[:-1]):
        assert _said(wrong, data) != "agreed", wrong


@no_scan
def test_two_packages_columns_are_no_halves():
    same = [(str(i + 1), a, str(i + 1), b) for i, (a, b) in enumerate((("VDD", "GND"), ("SDA", "SCL"), ("GND", "VDD"), ("SCL", "SDA")))]
    wide = [("1", "VDD", "5", "SDA"), ("2", "GND", "6", "SCL"), ("3", "RXD", "7", "OUT"), ("4", "TXD", "9", "NC")]    # (no 8)
    for rows, heads in ((same, NUMS), (wide, NUMS), (None, ("SOIC NUM", "Pin Name", "QFN NUM", "Pin Name")),
                        (None, ("Pin NUM", "Pin Name", "Ball NUM", "Pin Name"))):
        assert all(len(t["heads"]) == 2 for t in PG.tables(_halves(rows, heads))), (rows, heads)
    # names outside, numbers inside: whose number is whose is not plain
    mirrored = [(a, str(i + 1), str(i + 5), b) for i, (a, b) in enumerate(HALF)]
    assert all(len(t["heads"]) == 2 for t in PG.tables(_halves(mirrored, ("Pin Name", "Pin NUM", "Pin NUM", "Pin Name"))))


@no_scan
def test_a_small_n_is_the_symbols_bar_and_nothing_else():
    data = _halves()
    for n, name in (("5", "RST"), ("2", "LED/MODE"), ("2", "~{LED}/MODE"), ("2", "~{MODE}"), ("5", "~{RS}")):
        assert _said(_rename(TWO, n, name), data) != "agreed", (n, name)
    row = lambda t: {"name": [[{"text": t, "barred": False, "over": (), "x0": 0}]], "nums": ["1"], "say": ""}
    assert PG._low_n("~{RST}", row("nRST")) and PG._low_n("~{INT}/CLK", row("nINT/CLK"))
    for want, printed in (("RST", "nRST"), ("~{RST}", "NRST"), ("~{C}", "nC"), ("~{ref}", "nref"), ("INT/~{CLK}", "nINT/CLK"), ("~{RST}", "RST")):
        assert not PG._low_n(want, row(printed)), (want, printed)


# ---------------------------------------------------------------- a letter pypdf puts on another line
def _chars(*words):
    return [(c, x + 5 * k, y) for t, x, y in words for k, c in enumerate(t)]


def test_a_letter_goes_back_to_its_line():
    page = _chars(("8", 338, 205), ("V", 356, 205), ("CC", 361.6, 204.8), ("E0", 271, 205))
    runs = [(338, 205, "8", 8), (356, 297, "V", 8), (361.6, 204.8, "CC", 5.2), (271, 205, "E0", 8)]
    assert PT._on_their_line(runs, page)[1] == (356, 205, "V", 8)
    assert PT._on_their_line(runs[:1] + [(356, 205, "V", 8)] + runs[2:], page)[1] == (356, 205, "V", 8)
    stays = lambda r, p: PT._on_their_line(r, p) == r
    assert stays(runs, page + _chars(("V", 356, 120)))                     # two places it may be
    assert stays(runs, [(c, x + (30 if c == "V" else 0), y) for c, x, y in page])      # at another x
    assert stays([runs[0], runs[1], runs[3]], page)                        # nothing that goes on after it
    off = [(x, y - 100, t, s) for x, y, t, s in runs]                         # a form at its own place: all of it off
    assert stays(off, page)


# ---------------------------------------------------------------- another die of the family
def _outline(names, top=600, x=300, wide=80):
    half, out = len(names) // 2, []
    for i, n in enumerate(names):
        left, row = i < half, i if i < half else len(names) - 1 - i
        out += [(x if left else x + wide, top - 14 * row, 8, str(i + 1)),
                (x - 8 - 5 * len(n) if left else x + wide + 14, top - 14 * row, 8, n)]
    return out


A = ["PA00", "PA01", "PA02", "GND", "PA03", "PA04", "PA05", "VDD"]
B = ["PA01", "PA00", "PA02", "GND", "PA03", "PA04", "PA05", "VDD"]


def _family(*pages):
    return _pdf(*[[(60, 740, 12, h)] + [(60, 722, 9, "SOIC8 Pinout")] + _outline(n) for h, n in pages])


def _shown(data, part):
    return PD.pages(data, part, packages=["SOIC-8"])


@no_scan
def test_the_other_dies_page_is_left_out():
    data = _family(("5.1 XY D21ExxA/B and XY DA1ExxA", A), ("5.2 XY D21ExxL", B))
    assert _shown(data, "ATXYD21E18A-AU") == [1] and _shown(data, "XYD21E18L-AU") == [2]
    for part in ("ATXYD21E18C-AU", "ATXYD21G18A-AU", "ATXYD21E18AL-AU", "ATXYD21E18A", "ATXYD21E1A-AU"):        # none fits, or no package code
        assert _shown(data, part) == [1, 2], part


@no_scan
def test_two_pages_that_fit_or_a_plain_heading_leave_all():
    assert _shown(_family(("5.1 XY D21ExxA/B", A), ("5.2 XY D21ExxB/C", B)), "ATXYD21E18B-AU") == [1, 2]
    assert _shown(_family(("5.1 XY D21ExxA/B", A), ("5.2 Other pinouts", B)), "ATXYD21E18B-AU") == [1, 2]
    for line in ("See XY D21ExxA", "5.1 XY D21ExxA pins", "Exx", "5.1 XY D21E18A", "", "5 V"):
        assert PD.family_heading(line) == [], line


# ---------------------------------------------------------------- the maker's names
KICAD = [("1", "I1"), ("2", "I2"), ("3", "I3"), ("4", "GND"), ("5", "COM"), ("6", "O3"), ("7", "O2"), ("8", "O1")]
TYPES = {**{n: "input" for n in "123"}, "4": "power_in", "5": "passive", **{n: "open_collector" for n in "678"}}
MAKER = {"1": "1B", "2": "2B", "3": "3B", "4": "E", "5": "COM", "6": "3C", "7": "2C", "8": "1C"}
ROWS = [("1B", "1", "I", "Input"), ("2B", "2", "I", "Input"), ("3B", "3", "I", "Input"), ("1C", "8", "O", "Output"),
        ("2C", "7", "O", "Output"), ("3C", "6", "O", "Output"), ("COM", "5", "-", "Common cathode"),
        ("E", "4", "-", "Common emitter, tied to ground")]
PACK = ("SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC", "8-SOIC")


def _sheet(rows=ROWS, drawing=None, title="D Package 8-Pin SOIC Top View", heads=("NAME", "PIN NO.", "TYPE", "DESCRIPTION")):
    names = [(drawing or MAKER)[str(k)] for k in range(1, 9)]
    return _pdf([(200, 740, 9, "XY2003A Pin Configuration"), (200, 726, 9, title)] + _outline(names, top=700)
                + [(60, 520, 9, "Table 4-1. Pin Functions")] + _grid(heads, rows, (70, 60, 50, 250), top=505))


def _names(data, pins=KICAD, types=TYPES, part="XY2003ADR", pack=PACK):
    return MN.maker_names(data, pins, types, part, pack)


@no_scan
def test_the_makers_names_from_its_table_and_its_drawing():
    got, why = _names(_sheet())
    assert got == {n: x for n, x in MAKER.items() if x != "COM"} and "page 1" in why, why


@no_scan
def test_names_that_may_be_another_pins_are_refused():
    data = _sheet()
    for pins in (_swap(KICAD, "1", "2"), _swap(KICAD, "4", "5"), [(str(9 - int(n)), nm) for n, nm in KICAD],
                 _rename(KICAD, "4", "VCC"), _rename(KICAD, "1", "~{I1}"), _rename(KICAD, "1", "A1"), _rename(KICAD, "8", "Q1"), _rename(KICAD, "1", "E"), KICAD[:-1], KICAD + [("9", "EP")]):
        assert _names(data, pins)[0] == {}, pins
    assert _names(data, _swap(KICAD, "1", "8"), {**TYPES, "1": "open_collector", "8": "input"})[0] == {}
    assert _names(data, types={**TYPES, "1": "output"})[0] == {} == _names(data, types={})[0]
    assert _names(data, part="XY2803ADW")[0] == {}                          # a sheet that does not name the part


@no_scan
def test_the_table_and_the_drawing_have_to_say_the_same():
    for bad in ({**MAKER, "1": "2B", "2": "1B"}, {**MAKER, "4": "COM", "5": "E"}, {str(9 - int(n)): x for n, x in MAKER.items()}):
        assert _names(_sheet(drawing=bad))[0] == {}, bad
    only_table = _pdf([(60, 740, 9, "XY2003A Pin Functions")] + _grid(("NAME", "PIN NO.", "TYPE", "DESCRIPTION"), ROWS, (70, 60, 50, 250)))
    assert _names(only_table)[0] == {}
    assert _names(_sheet(title="PW Package 8-Pin TSSOP Top View"))[0] == {}               # another package's drawing
    assert _names(_sheet(heads=("NAME", "TSSOP", "TYPE", "DESCRIPTION")))[0] == {}         # another package's column


SMB = [("1", "A1"), ("2", "A0"), ("3", "~{ALERT}"), ("4", "SDA"), ("5", "SCL"), ("6", "VS"), ("7", "GND"), ("8", "OUT")]


@no_scan
def test_a_bar_the_maker_prints_nowhere_is_no_difference_and_stays():
    plain = {n: x.strip("~{}") for n, x in SMB}
    rows = lambda say="Alert, active low": [(x, n, "O" if n in "38" else "I", say if n == "3" else "Text") for n, x in plain.items()]
    types = {n: "input" for n, _ in SMB}
    ask = lambda data, pins=SMB: _names(data, pins, types)[0]
    assert ask(_sheet(rows(), plain)) == {"3": "~{ALERT}"}
    assert ask(_sheet(rows("Alert signal"), plain)) == {}                              # KiCad's word alone: its library has wrong bars too
    for say in ("Alert, active high", "Alert. High when the limit is passed", "Goes above 2 V on an alert"):
        assert ask(_sheet(rows(say), plain)) == {}, say
    assert ask(_sheet(rows(), plain), _swap(SMB, "3", "5")) == {} == ask(_sheet(rows(), plain), _rename(SMB, "3", "~{FAULT}"))
    assert ask(_sheet([(x if x != "ALERT" else "~ALERT", *r) for x, *r in rows()], plain)) == {}       # the table draws the bar
    page = _outline([plain[str(k)] for k in range(1, 9)], top=700)
    x, y = next((i[0], i[1]) for i in page if i[3] == "ALERT")
    drawn = _pdf([(200, 740, 9, "XY2003A Pin Configuration"), ("bar", x, x + 28, y + 7.5)] + page + [(60, 520, 9, "Table 4-1. Pin Functions")]
                 + _grid(("NAME", "PIN NO.", "TYPE", "DESCRIPTION"), rows(), (70, 60, 50, 250), top=505))
    assert ask(drawn) == {}                                                       # the drawing draws it
    assert ask(_sheet(rows(), plain), _rename(SMB, "8", "ALERT")) == {}               # Q beside Q-bar


def _written(tmp_path, by="U1", **more):
    run = L.Run.__new__(L.Run)
    run.out = Path(tmp_path)
    path = str(run.out / "x.SchLib")
    sym = {"name": "XY2003A", "designator": "U?", "label_at": ((0, 60), (0, -60)), "prims": [("rect", -40, -50, 40, 50, 1, "body")] + [
        ("pin", {"num": n, "name": nm, "type": TYPES[n], "show_name": True, "show_num": True}, *(("left", -40, 30 - 10 * (int(n) - 1)) if int(n) < 5
         else ("right", 40, -10 * (7 - int(n)))), 10) for n, nm in KICAD]}
    AL.write_schlib(path, [sym])
    run.syms = {path: sym}
    st = {"name": "U1", "symbol": {"file": "x.SchLib", "by": by, "source": "kicad:X:XY2003A", **more}}
    return run, st, path


@lite
def test_the_names_are_written_on_the_parts_own_symbol(tmp_path):
    run, st, path = _written(tmp_path)
    assert run.write_pin_names(st, {"1": "1B", "4": "E"})
    now = {p[1]["num"]: (p[1]["name"], p[1]["type"]) for p in run.syms[path]["prims"] if p[0] == "pin"}
    assert now["1"] == ("1B", "input") and now["4"] == ("E", "power_in") and now["2"][0] == "I2"
    assert st["symbol"]["pin_names"] == {"1": "1B", "4": "E"} and b"1B" in Path(path).read_bytes()
    item = {"symbol": {}, "footprint": {}}
    try:
        L.apply_state(item, st, {})
    except KeyError:                                     # (the rest of a plan item is not what this looks at)
        pass
    assert item["symbol"]["pin_names"] == {"1": "1B", "4": "E"}


@lite
def test_a_symbol_that_differs_by_its_bar_alone_is_right_as_it_is(tmp_path, monkeypatch):
    run, st, path = _written(tmp_path, "U2")                                        # (another part's file too: nothing has to be written)
    st["tried"], sym, before = [], run.syms[path], Path(path).read_bytes()
    pins = [("1", "~{I1}"), ("2", "I2")]
    said = {"1": "~{I1}"}
    monkeypatch.setattr(MN, "maker_names", lambda *a: (said, "the table and the drawing"))
    ask = lambda: run.write_maker_names(st, "X:Y", "XY2003ADR", pins, sym, b"%PDF", PACK)
    assert ask() == "the table and the drawing" and Path(path).read_bytes() == before and "pin_names" not in st["symbol"]
    said["2"] = "2B"
    assert ask() == ""                                                              # a name to write, and the symbol is shared
    st["symbol"]["by"] = "U1"
    assert ask() and st["symbol"]["pin_names"] == {"2": "2B"}


@lite
def test_a_shared_or_chosen_symbol_is_not_renamed(tmp_path):
    for by, more in (("U2", {}), ("U1", {"chosen": True})):
        run, st, path = _written(tmp_path, by, **more)
        before = Path(path).read_bytes()
        assert not run.write_pin_names(st, {"1": "1B"}) and Path(path).read_bytes() == before and "pin_names" not in st["symbol"]


@lite
def test_the_kicad_export_takes_the_renamed_symbol(tmp_path):
    from ecadlib import kicad_export as KE, sexpr
    run, st, path = _written(tmp_path)
    assert run.write_pin_names(st, {"1": "1B"})
    item = {"name": "U1", "source": {"symbol": "kicad:X:XY2003A"}, "symbol": {"file": "x.SchLib", "pin_names": {"1": "1B"}}}
    sym, how = KE.load_symbol(item, Path(tmp_path), None, [], "XY2003A", [])       # (no http: KiCad's own is not asked for)
    names = {str(sexpr.first(p, "number")[1]).strip('"'): str(sexpr.first(p, "name")[1]).strip('"')
             for u in sexpr.find(sym, "symbol") for p in sexpr.find(u, "pin")}
    assert names["1"] == "1B" and names["2"] == "I2" and "the maker's names" in how, (names, how)


@no_scan
def test_kicads_bar_is_never_taken_off_whatever_the_words_are():
    maker = {**MAKER, "1": "EN", "2": "RESET", "3": "FLG"}
    kicad = [(n, {"1": "~{EN}", "2": "RESET", "3": "FLG"}.get(n, x)) for n, x in maker.items()]

    def ask(say, more=()):
        rows = [("EN", "1", "I", say), ("RESET", "2", "I", "Input"), ("FLG", "3", "I", "Input")] + ROWS[3:]
        names = [maker[str(k)] for k in range(1, 9)]
        data = _pdf([(200, 740, 9, "XY2003A Pin Configuration"), (200, 726, 9, "D Package 8-Pin SOIC Top View")] + _outline(names, top=700)
                    + [(60, 520, 9, "Table 4-1. Pin Functions")] + _grid(("NAME", "PIN NO.", "TYPE", "DESCRIPTION"), rows, (70, 60, 50, 250), top=505),
                    [(60, 700, 9, t) for t in more or ("Notes",)])
        return MN.maker_names(data, kicad, TYPES, "XY2003ADR", PACK)[0]
    keeps = {"1": "~{EN}"}
    assert ask("Enable input") == {} == ask("Enable input", ["RESET is active high."]) == ask("Enable input", ["The bar may be KiCad's mistake."])
    assert ask("Active low") == keeps == ask("Enable input", ["EN is an active-low input."])
    for say in ("Logic low turns on the switch", "Enable, low = on", "A high level turns it off", "Drive below 0.4 V to enable", "Pull to ground to enable",
                "Enable (L = on)", "See the function table", "Connect to VDD to shut the part down", "Active low"):
        assert ask(say) in (keeps, {}), say                   # words it does not know hold; the bar never goes
    for say in ("EN is an active-low input.", "Pull EN low to turn on the switch.", "The device wakes up with EN low.", "RESET is active high.",
                "The EN input may be ordered active high or active low.", "Polarity bit of EN: 1 = active-high, 0 = active-low (default)."):
        assert ask("Enable input", [say]) in (keeps, {}), say
    # the sheet says that the pin is active high: KiCad's bar is wrong, or the part another version
    for say in ("Enable, active high", "Enable. Logic high turns on the switch", "Enable (H = on)", "Drive above 2 V to enable", "High for normal operation"):
        assert ask(say) == {}, say
    for say in ("EN is an active-high input.", "The enable input is active high.", "EN is asserted high.", "Pull EN high to turn on the switch.",
                "Pull EN low to shut down the switch."):
        assert ask("Enable input", [say]) == {}, say


@no_scan
def test_a_name_printed_with_a_bar_and_without_one_is_held():
    maker = {**MAKER, "1": "EN", "2": "SDA", "3": "SCL"}
    kicad = [(n, {"1": "~{EN}"}.get(n, x)) for n, x in maker.items()]
    rows = [("EN", "1", "I", "Enable input, active low"), ("SDA", "2", "I", "Input"), ("SCL", "3", "I", "Input")] + ROWS[3:]
    grid = lambda rows, top: _grid(("NAME", "PIN NO.", "TYPE", "DESCRIPTION"), rows, (70, 60, 50, 250), top=top)

    def ask(second, pins=kicad):
        data = _pdf([(200, 740, 9, "XY2003A Pin Configuration"), (200, 726, 9, "D Package 8-Pin SOIC Top View")] +
                    _outline([maker[str(k)] for k in range(1, 9)], top=700) + [(60, 520, 9, "Table 4-1. Pin Functions")] + grid(rows, 505), second)
        return MN.maker_names(data, pins, TYPES, "XY2003ADR", PACK)[0]
    other = lambda name: [(60, 740, 9, "Table 4-2. Pin Functions, XY2004A")] + grid([(name, "1", "I", "Enable input, active low")] + rows[1:], 700)
    assert ask([(60, 700, 9, "Notes")]) == {"1": "~{EN}"} == ask(other("EN"))
    for name in ("~EN", "/EN", "EN#", "nEN"):
        assert ask(other(name)) == {}, name


def test_active_low_said_of_something_else_proves_no_bar():
    """KiCad's bar is wrong, and the sheet says "active low" of another device, output or setting (review of PR 518)."""
    theirs = {"1": "EN", "2": "SDA", "3": "FLAG"}
    says = lambda row, *page: MN._low_in_words("1", "~{EN}", row, page, theirs)
    for t in ("Active low", "EN active-low input.", "I Active-low enable input. Tie to GND for start-up", "Input, active low"):
        assert says(t), t
    assert says("Input", "EN is an active-low input. More.") and not says("Input", "Active low enable.")
    for t in ("In the XY2004A, EN is active low.", "EN is not active low.", "EN (active low on XY2004A)", "EN internally drives an active-low latch.",
              "The FLAG output is active low", "EN can be configured as active low.", "EN is active low in mode B.",
              "XY2004A version. Active low", "XY2004A only; active low", "XY2004A version. EN is active low.",
              "The fault output is active low", "Active low interrupt output", "Is EN active low?", "EN Option B: active low"):
        assert not says(t) and not says("Input", t), t


@no_scan
def test_the_bar_stays_on_its_function_when_another_is_renamed():
    maker = {**MAKER, "1": "INT/CLOCK", "2": "RESET", "3": "ENABLE"}
    rows = [("INT/CLOCK", "1", "I", "Input, active low."), ("RESET", "2", "I", "Input, active low."), ("ENABLE", "3", "I", "Input.")] + ROWS[3:]

    def ask(**names):
        return _names(_sheet(rows, maker), [(n, names.get("p" + n, x)) for n, x in maker.items()])[0]
    assert ask(p1="~{INT}/CLK", p2="~{RESET}") == {"1": "~{INT}/CLOCK", "2": "~{RESET}"} and ask(p1="~{INT}/CLOCK", p2="~{RST}", p3="EN") == {"1": "~{INT}/CLOCK", "2": "~{RESET}", "3": "ENABLE"}
    for wrong in (dict(p1="~{ALERT}/CLK"), dict(p1="~{CLK}/INT"), dict(p1="~{INT}"), dict(p1="~{INT}/SQW"), dict(p2="~{CS}")):
        assert ask(**wrong) == {}, wrong


def test_only_the_spellings_of_one_word_are_one_name():
    for a, b in (("IN1", "1IN"), ("INPUT", "IN"), ("V_{OUT}", "VOUT"), ("RST", "RESET"), ("EN2", "ENABLE2"), ("CLK", "CLOCK"), ("O3", "OUT3")):
        assert MN._same(a, b) and MN._same(b, a), (a, b)
    for a, b in (("EN", "SHDN"), ("IN+", "IN-"), ("INP", "INN"), ("RX", "TX"), ("SDA", "SCL"), ("D+", "D-"), ("S", "R"), ("SET", "RESET"), ("HO", "LO"),
                 ("HIN", "LIN"), ("HS", "LS"), ("A", "K"), ("SOURCE", "DRAIN"), ("SDI", "SDO"), ("MISO", "MOSI"), ("CTS", "RTS"), ("OSCI", "OSCO"), ("EN", "DIS"),
                 ("REF", "FB"), ("BST", "SW"), ("DIR", "OE"), ("IN", "OUT"), ("I1", "I2"), ("I1", "1B"), ("O1", "1C"), ("GND", "E"), ("AGND", "GND"), ("VIN", "VOUT"),
                 ("XIN", "XOUT"), ("Q", "D"), ("A1", "B1"), ("A12", "1A2"), ("1", "2"), ("VCC", "GND"), ("C1+", "C1-"), ("PHASE", "ENABLE")):
        assert not MN._same(a, b, "input", "ground") and not MN._same(b, a, "input", "ground"), (a, b)
    kinds = {**MAKER, "1": "1A"}
    assert MN._array(MAKER) and not MN._array(kinds)                              # (gate inputs A and B are no transistor's base)
    assert MN._same("I1", "1B", "input", "", True) and not MN._same("I1", "1B", "output", "", True) and not MN._same("GND", "E", "power_in", "Emitter", True)
