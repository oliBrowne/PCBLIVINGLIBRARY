"""The text check that releases a symbol asks whose pin table it agreed with (audit 2026-12-21: REL-3, REL-14, DS9 and
the 'PB5/RESET#' item of 2026-11-25). A library symbol's check (check_library) passes the guards a datasheet read's does.
The parts and pages are made up."""
from ecadlib import pin_sources as PS
from ecadlib import pin_text as PT
from tests.test_name_match_autocheck import _Run, _chain
from tests.test_pin_sources_1209 import _pdf

SOT = [("1", "OUT"), ("2", "GND"), ("3", "IN+"), ("4", "IN-"), ("5", "VCC")]
SC70 = [("1", "IN+"), ("2", "GND"), ("3", "IN-"), ("4", "OUT"), ("5", "VCC")]
READ = lambda data, pins, **k: PS.check_pdf(data, pins, pin_count=len(pins), blank=True, **k)["status"]
LIBRARY = lambda data, pins, **k: PS.check_library(data, pins, **k)["status"]
BOTH = (READ, LIBRARY)


def _page(*texts, bars=()):
    return _pdf(*[[(60, 740 - 14 * k, 10, ln) for k, ln in enumerate(t.split("\n")) if ln] + list(bars) for t in texts])


def _table(title, pins, head="PIN NAME DESCRIPTION", say="Some words"):
    return "\n".join([title, head] + [f"{n} {nm} {say}" for n, nm in pins])


def test_two_packages_tables_on_one_page_confirm_no_wrong_list():
    data = _page("XYZ321 single amplifier\n" + _table("Pin Functions: SOT-23-5 (DBV)", SOT) + "\n"
                 + _table("Pin Functions: SC-70-5 (DCK)", SC70))
    for ask in BOTH:
        assert ask(data, SC70, part="XYZ321DBV", package=("SOT-23-5",)) != "agreed"
        assert ask(data, SOT, part="XYZ321DCK", package=("SOT-353_SC-70-5",)) != "agreed"


def test_only_another_packages_table_is_printed():
    to92 = [("1", "EMITTER"), ("2", "BASE"), ("3", "COLLECTOR")]
    for title in ("Pin configuration TO-92", "TO-92\nPIN FUNCTIONS", "Pin Functions: TO-92 (LP)"):
        data = _page("XYZ3904 / XYZT3904 NPN transistor\nTO-92 and SOT-23", _table(title, to92), "Package outline SOT-23\nsee drawing")
        for ask in BOTH:
            assert ask(data, to92, part="XYZT3904", package=("SOT-23", "SOT-23-3")) != "agreed", title
            assert ask(data, to92, part="XYZ3904", package=("TO-92_Inline",)) == "agreed", title       # its own table
            assert ask(data, to92, part="XYZ3904") == "agreed", title                                # package not known


def test_a_heading_that_names_the_own_package_too_or_none_stands():
    for title, package in (("Pin Functions: SOT-23-5 and SC-70-5", "SOT-23-5"), ("Pin Functions: VSSOP (DGK)", "MSOP-8_3x3mm_P0.65mm"),
                           ("Pin Functions: TSOT-23", "SOT-23-5"), ("Pin Functions", "SOT-23-5"), ("Pin Functions: ZQX", "SOT-23-5")):
        for ask in BOTH:
            assert ask(_page(_table(title, SOT)), SOT, part="XYZ321", package=(package,)) == "agreed", (title, package)
    figure = "Figure 1. SO-8 thermal resistance\n" + _table("Pin Functions", SOT)       # another section's caption over it
    assert READ(_page(figure), SOT, package=("SOT-23-5",)) == "agreed"


def test_the_column_that_agrees_is_headed_for_another_package():
    # the SOIC column has more pins, so it is not compared: the TSSOP column agreed for the SOIC part
    rows = [("IN", "2", "1"), ("OUT", "1", "2"), ("GND", "7", "3"), ("SYNC", "9", "4"), ("VCC", "14", "5")]
    data = _page("Pin Functions\nNAME SOIC TSSOP\n" + "\n".join(f"{nm} {a} {b} Some words" for nm, a, b in rows))
    tssop = [(b, nm) for nm, _, b in rows]
    for ask in BOTH:
        assert ask(data, tssop, package=("SOIC-14_3.9x8.7mm_P1.27mm",)) != "agreed"
        assert ask(data, tssop, package=("TSSOP-8_3x3mm_P0.65mm",)) == "agreed"
    one = _page("Pin Functions\nNAME TSSOP\n" + "\n".join(f"{nm} {b} Some words" for nm, _, b in rows))
    for ask in BOTH:
        assert ask(one, tssop, package=("SOIC-14_3.9x8.7mm_P1.27mm",)) != "agreed"
        assert ask(one, tssop, package=("TSSOP-8_3x3mm_P0.65mm",)) == "agreed"


def test_same_numbers_under_both_packages_stand_for_either():
    data = _page("Pin Functions\nNAME SOIC TSSOP\n" + "\n".join(f"{nm} {n} {n} Some words" for n, nm in SOT))
    for package in ("SOIC-8", "TSSOP-8"):
        assert LIBRARY(data, SOT, package=(package,)) == "agreed"
        assert LIBRARY(data, SC70, package=(package,)) != "agreed"


ISO0 = [("1", "VDD1"), ("2", "VIA"), ("3", "VIB"), ("4", "GND1"), ("5", "GND2"), ("6", "VOB"), ("7", "VOA"), ("8", "VDD2")]
ISO1 = [("1", "VDD1"), ("2", "VOA"), ("3", "VIB"), ("4", "GND1"), ("5", "GND2"), ("6", "VOB"), ("7", "VIA"), ("8", "VDD2")]


def test_a_sibling_devices_table_on_the_same_page():
    # titles as Analog Devices prints them, the maker's lower-case letter in the number
    tables = [_table(f"Table {k}. XDuM140{d} Pin Function Descriptions", p, "Pin No. Mnemonic Description")
              for k, d, p in ((15, 0, ISO0), (16, 1, ISO1))]
    for page in ("\n".join(tables), "\n".join(tables[::-1])):
        for ask in BOTH:
            assert ask(_page(page), ISO1, part="XDUM1401ARZ", package=("SOIC-8",)) == "agreed"
            assert ask(_page(page), ISO0, part="XDUM1401ARZ", package=("SOIC-8",)) != "agreed"
            assert ask(_page(page), ISO0, part="XDUM1400ARZ", package=("SOIC-8",)) == "agreed"
    for ask in BOTH:                                   # only the sibling's table is there
        assert ask(_page(tables[0]), ISO0, part="XDUM1401ARZ", package=("SOIC-8",)) != "agreed"
        untitled = "\n".join(_table("Pin Functions", p) for p in (ISO0, ISO1))
        assert ask(_page(untitled), ISO0, part="XDUM1401ARZ") != "agreed"


def test_a_siblings_table_whose_inputs_are_matched_by_class():
    one = "Pin Functions: XPA340\nNAME SOT-23 SOIC\n-IN 4 2 Input\n+IN 3 3 Input\nOUT 1 6 Output\nV- 2 4 Supply\nV+ 5 7 Supply\n"
    two = "Pin Functions: XPA2340\nNAME SOIC\n" + "\n".join(f"{nm} {n} Some words" for nm, n in (
        ("-IN A", 2), ("+IN A", 3), ("-IN B", 6), ("+IN B", 5), ("OUT A", 1), ("OUT B", 7), ("V-", 4), ("V+", 8)))
    kicad = [("1", ""), ("2", "-"), ("3", "+"), ("4", "V-"), ("5", "+"), ("6", "-"), ("7", ""), ("8", "V+")]
    crossed = [("1", ""), ("2", "+"), ("3", "-"), ("4", "V-"), ("5", "+"), ("6", "-"), ("7", ""), ("8", "V+")]
    data = _page(one + two)
    assert LIBRARY(data, kicad, part="XPA2340UA", package=("SOIC-8",)) == "agreed"
    assert LIBRARY(data, crossed, part="XPA2340UA", package=("SOIC-8",)) != "agreed"
    assert LIBRARY(data, kicad, part="XPA4340UA", package=("SOIC-8",)) != "agreed"


def test_a_no_connect_of_another_packages_column_is_no_second_table():
    gate = [("1", "A"), ("2", "B"), ("3", "GND"), ("4", "Y"), ("5", "VCC")]
    wide = "Pin Functions\nNAME DBV DRY\nA 1 1 Input\nB 2 2 Input\nGND 3 3 Ground\nNC 5 Not connected\nVCC 5 6 Supply\nY 4 4 Output"
    assert LIBRARY(_page(wide), gate, package=("SOT-23-5",)) == "agreed"
    # the row as wide as the others gives the number itself, and a table of its own under a heading is another one
    assert LIBRARY(_page(wide.replace("NC 5 Not", "NC 5 5 Not")), gate, package=("SOT-23-5",)) != "agreed"
    assert LIBRARY(_page(wide.replace("NC 5 Not connected\n", "") + "\nPin Functions\nNAME NO.\nNC 5 Not connected"),
                   gate, package=("SOT-23-5",)) != "agreed"


PORT = [("1", "PB5/RESET"), ("2", "SCL"), ("3", "SDA"), ("4", "GND"), ("5", "MOSI"), ("6", "MISO"), ("7", "SCK"), ("8", "VCC")]


def test_a_printed_mark_on_one_function_is_not_lost_in_a_library_symbol():
    for printed in ("PB5/RESET#", "PB5/~RESET"):
        data = _page(_table("Pin Functions", [("1", printed)] + PORT[1:]))
        for ask in BOTH:
            assert ask(data, PORT) != "agreed", printed
            assert ask(data, [("1", "PB5/~{RESET}")] + PORT[1:]) == "agreed", printed
    plain = _page(_table("Pin Functions", PORT))
    for ask in BOTH:
        assert ask(plain, PORT) == "agreed" and ask(plain, [("1", "PB5/RESET#")] + PORT[1:]) != "agreed"


SUP = [("1", "GND"), ("2", "RESET"), ("3", "TEST"), ("4", "CT"), ("5", "VDD")]


def _sup(name="RESET", say="Active-low reset output, open drain"):
    return f"Pin Functions\nPIN NAME DESCRIPTION\n1 GND Ground\n2 {name} {say}\n3 TEST Test input\n4 CT Delay capacitor\n5 VDD Supply"


def test_a_row_that_says_active_low_beside_a_name_without_a_mark():
    for say in ("Active-low reset output, open drain", "Reset output, active low", "Low active reset"):
        for ask in BOTH:
            v = ask(_page(_sup(say=say)), SUP)
            assert v == "unchecked", say
    v = PS.check_library(_page(_sup()), SUP)
    assert "active low" in v["why"] and not v.get("doubt")                       # the pinout drawing may still settle it
    for ask in BOTH:
        assert ask(_page(_sup(say="Active-high reset output")), SUP) == "agreed"
        assert ask(_page(_sup("RESETB")), [(n, "RESETB" if n == "2" else nm) for n, nm in SUP]) == "agreed"
        assert ask(_page(_sup("RESET#")), [(n, "~{RESET}" if n == "2" else nm) for n, nm in SUP]) == "agreed"
        assert ask(_page(_sup("RESET#")), SUP) != "agreed"


def test_a_stray_line_over_a_block_diagrams_label_is_no_bar():
    names = [("1", "CH7"), ("2", "GND"), ("3", "DOUT"), ("4", "CLK"), ("5", "VDD")]
    label = [(300, 200, 10, "CH7*")]
    over = lambda a, b: [("bar", 300 + 7.22 * a, 300 + 7.22 * b, 208.6)]
    data = _page(_table("Pin Functions", names), bars=label + over(1.05, 1.9))
    assert LIBRARY(data, names) == "agreed"
    data = _page(_table("Pin Functions", names), bars=label + over(0, 1.9))      # from the first letter on: a bar
    assert LIBRARY(data, names) != "agreed"


def test_every_release_route_asks_whose_table_it_is():
    from ecadlib import librarian as L, sexpr
    land, case = "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", '8-SOIC (0.154", 3.90mm Width)'
    tables = "\n".join(_table(f"Table {k}. XDuM140{d} Pin Function Descriptions", p, "Pin No. Mnemonic Description")
                       for k, d, p in ((15, 0, ISO0), (16, 1, ISO1)))

    class Run(_Run):
        def datasheet_pdf(self, item, ln, row, st, mpn):
            return _page(tables), "x.pdf"

        def drawn_kicad_pins(self, *a, **k):
            return None

        def kicad(self):
            k = super().kicad()
            k.footprints = {land.split(":")[1]: ["Package_SO"]}
            return k
    row = {"src_package": case, "src_package_device": "8-SOIC", "src_package_from": "digikey", "src_several": "", "src_mpn": "XDUM1401ARZ"}
    item = {"footprint": {"kicad": ""}, "description": "", "name": "XDUM1401ARZ"}
    line = {"footprint": "", "description": "", "value": ""}
    for pins, right in ((ISO1, True), (ISO0, False)):
        chain = _chain("XDUM1401A", pins, land)
        st = {"hint_fp": land, "tried": []}
        assert Run().variant_agrees(st, item, line, row, None, "XDUM1401ARZ", "Isolator:XDUM1401A", chain) is right, st["tried"]
        st = {"footprint": {"source": f"standard:{land}"}, "tried": []}
        text = "(kicad_symbol_lib " + sexpr.dumps(chain[0]) + ")"
        assert Run().pinout_agrees(st, item, line, row, "XDUM1401ARZ", text, "XDUM1401A") is right, st["tried"]
        res = {"symbol": {"pins": [{"num": n, "name": nm} for n, nm in pins]}, "spec": {"pin_count": 8}, "cross_check": {}}
        job = {"data": _page(tables), "part": "XDUM1401ARZ", "search_package": land, "search_case": case, "search_device": "8-SOIC"}
        assert bool(L.read_confirmed(res, job, ["symbol"])) is right


def test_a_word_run_on_to_the_marked_name_confirms_only_that_mark():
    word = [(0, "CS/SHDNDIN", False, (True, True) + (False,) * 8)]
    row = [(0, "4", False, (False,)), (20, "CS/SHDN", False, (True, True) + (False,) * 5)]
    held = lambda name: PS._part_bars([("3", "GND"), ("4", name)], [row, word])
    assert held("~{CS}/SHDN") is None
    for wrong in ("CS/SHDN", "CS/~{SHDN}", "~{CS/SHDN}"):
        assert held(wrong), wrong
    assert PS._part_bars([("3", "CS"), ("4", "~{CS}/SHDN")], [row, word])[0] is True     # another pin's CS has none


def test_drawings_beside_the_table_are_no_second_table_and_a_wrong_one_is():
    amp = [("1", "OUT"), ("2", "GND"), ("3", "IN+"), ("4", "IN-"), ("5", "REF"), ("6", "VS")]
    kicad = [("1", ""), ("2", "GND"), ("3", "+"), ("4", "-"), ("5", "REF"), ("6", "V+")]
    table = "Pin Functions\nNAME SOT-23 SC70\n" + "\n".join(f"{nm} {n} {m} Some words" for (n, nm), m in zip(amp, "624513"))
    data = _page("1OUT 6 VS\n2GND 5 REF\n3IN+ 4 IN-\nTop View\n" + table)
    assert LIBRARY(data, kicad, package=("SOT-23-6",)) == "agreed"
    noise = _page("1OUT 6 VS\n2GND 5 REF\n3IN+ 4 IN-\nTop View\n" + table + "\nLOW / 2 XPA181 reference")
    assert LIBRARY(noise, kicad, package=("SOT-23-6",)) == "agreed"
    crossed = [(n, {"3": "-", "4": "+"}.get(n, nm)) for n, nm in kicad]
    assert LIBRARY(data, crossed, package=("SOT-23-6",)) != "agreed"
    assert LIBRARY(_page("1OUT 6 VS\n2GND 5 REF\n3IN- 4 IN+\nTop View\n" + table), kicad, package=("SOT-23-6",)) != "agreed"
    names = [("1", "OUTA"), ("2", "FBA"), ("3", "ENA"), ("4", "GND"), ("5", "ENB"), ("6", "FBB"), ("7", "OUTB"), ("8", "VCC")]
    small = _table("Pin Functions", names, "PIN NAME")
    lccc = "\n".join(f"{n} {nm}" for n, nm in ((9, "NC"), (10, "GND"), (11, "NC"), (12, "ENB"), (1, "NC"), (2, "OUTA"), (3, "NC")))
    assert LIBRARY(_page(lccc + "\n\n" + small), names, package=("SOIC-8",)) == "agreed"
    # the same list with no pin above this part's: another table for the same numbers
    assert LIBRARY(_page("\n".join(lccc.split("\n")[4:]) + "\n\n" + small), names, package=("SOIC-8",)) != "agreed"


def test_a_ruled_tables_row_that_says_active_low():
    from ecadlib import pin_grid as G
    from tests.test_text_1222 import _grid

    def ask(name, say, symbol):
        rows = [("GND", "1", "Ground"), (name, "2", say), ("TEST", "3", "Test input"), ("CT", "4", "Delay"), ("VDD", "5", "Supply")]
        data = _pdf(_grid(("NAME", "PIN", "DESCRIPTION"), rows, (80, 60, 350)))
        return (G.check(data, [(n, symbol if n == "2" else nm) for n, nm in SUP]) or {}).get("status")
    assert ask("OE", "Output enable", "OE") == "agreed"
    assert ask("OE", "Active-low output enable", "OE") == "unchecked"
    assert ask("~OE", "Active-low output enable", "~{OE}") == "agreed"      # the bar is drawn, and read
    assert ask("~OE", "Active-low output enable", "OE") != "agreed"


def test_a_bar_read_on_another_pin_name_shows_the_maker_draws_them():
    text = _sup("XRES", "Chip reset, active low").replace("3 TEST Test", "3 ALM Alarm")
    pins = [("1", "GND"), ("2", "XRES"), ("3", "~{ALM}"), ("4", "CT"), ("5", "VDD")]
    y = 740 - 14 * 4 + 9
    bar = lambda a, b: [("bar", a, b, y)]
    assert LIBRARY(_page(text, bars=bar(68.5, 90)), pins) == "agreed"
    assert LIBRARY(_page(text, bars=bar(300, 330)), [(n, nm.strip("~{}")) for n, nm in pins]) == "unchecked"    # some other line
