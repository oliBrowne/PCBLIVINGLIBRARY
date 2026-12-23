"""KiCad's own symbol against the maker's pin table (new-chip test 2026-12-22): of 54 ready parts, STM32G070RBT6's pins
37 and 42 were hidden no-connects named NC/PA9 and NC/PA10 (the datasheet: PA9, PA10), STM32G0B1KET6N's pin 20 VDD
(VDDIO2), ADS1298IPAGR's pin 18 TESTP_PACE_OUT2 (TESTN_PACE_OUT2), STM32F401RET6's pin 13 VREF+ (VDDA/VREF+): a symbol
matched by its exact name was asked nothing. Rows as the PDFs print them.
Plain functions: python3 -m tests.run_all test_symbol_check_1222"""
from ecadlib import librarian as L, messages as M, symbol_check as SC
from tests.fixtures_lite import lite
from tests.test_datasheet_reading_1019 import _placed_pdf

# STM32G070's table: LQFP32, LQFP48 and LQFP64 columns; the row of PA11 is printed on two lines
G070 = """Table 11. Pin assignment and description (continued)
- 23 31 PB11 I/O FT_fa - ADC_IN15
- 24 32 PB12 I/O FT_a - ADC_IN16
- 25 33 PB13 I/O FT_f - USART3_CTS, TIM15_CH1N, -
- 26 34 PB14 I/O FT_f - -
- 27 35 PB15 I/O FT_c (3) TIM15_CH1N, TIM15_CH2, RTC_REFIN
18 28 36 PA8 I/O FT_c -
19 29 37 PA9 I/O FT_fd (3) SPI2_MISO, TIM15_BKIN, -
20 30 38 PC6 I/O FT (3) TIM3_CH1 -
- 31 39 PC7 I/O FT - TIM3_CH2 -
- - 40 PD8 I/O FT - -
PA11 (3)
22 33 43 (4) I/O FT_f USART1_CTS, TIM1_CH4, -
[PA9]"""
G070_PINS = [("31", "PB11"), ("32", "PB12"), ("33", "PB13"), ("34", "PB14"), ("35", "PB15"), ("36", "PA8"),
             ("38", "PC6"), ("39", "PC7"), ("40", "PD8")]


def _pins(named, *more):
    return [(n, nm, "bidirectional", False) for n, nm in named] + list(more)


def test_a_port_pin_hidden_as_not_connected_is_told_from_this_packages_column():
    got = SC.check({33: G070}, _pins(G070_PINS, ("37", "NC/PA9", "no_connect", True)))
    assert got["status"] == "contradicted" and got["column"] == 3, got
    assert [(n, a, b, why) for n, a, b, _, why in got["pins"]] == [("37", "NC/PA9", "PA9", "nc")], got
    assert SC.check({33: G070}, _pins(G070_PINS, ("37", "PA9", "bidirectional", False)))["status"] == "agreed"
    # a no-connect the table gives no row, or a no-connect row, is right
    assert SC.check({33: G070}, _pins(G070_PINS, ("50", "NC", "no_connect", True)))["status"] == "agreed"
    for row in ("- - 41 NC - - -", "- - 41 Not connected -", "- - 41 RFU - -"):
        assert SC.check({33: G070 + "\n" + row}, _pins(G070_PINS, ("41", "NC", "no_connect", True)))["status"] == "agreed", row


def test_the_supply_of_another_domain_the_inverse_pin_and_a_lost_supply():
    rows = lambda *odd: {p: "\n".join(f"{n} {nm} I/O FT" for n, nm in G070_PINS) + "\n" + "\n".join(odd) for p in (3,)}
    def why(row, ours):
        got = SC.check(rows(row), _pins(G070_PINS, ("20", ours, "power_in", False)))
        return got["pins"][0][4] if got["status"] == "contradicted" else got["status"]
    assert why("20 VDDIO2 S - -", "VDD") == "supply"
    assert why("20 VDDA/VREF+ S - -", "VREF+") == "supply-lost"
    assert why("20 TESTN_PACE_OUT2(1) Analog input/output", "TESTP_PACE_OUT2") == "inverse"
    assert why("20 PA10 I/O FT", "PA9") == "port"
    assert why("20 VSS S - -", "VDD") == "supply-ground"
    # one pin by another spelling, a function more or less, a rail's number, a name not known here: nothing said
    for row, ours in (("20 VDD_1 S - -", "VDD"), ("20 VDDA/VREF+ S - -", "VDDA"), ("20 AVDD S - -", "VDDA"),
                      ("20 PH3-BOOT0 I/O FT", "PH3"), ("20 PGND - Power ground", "GND"), ("20 VCC S - -", "VDD"),
                      ("20 NC - Reserved. Connect to ground", "GND"), ("20 VDD33USB S -", "VDD33_USB"),
                      ("20 VREF+ S - -", "VDDA"), ("20 FB I", "SENSE"), ("20 OSC32_IN I/O", "PC14"),
                      ("20 PC14-OSC32_IN (PC14) I/O", "PC14"), ("20 PB0-VDD_TCXO I/O", "PB0"), ("20 VDD S", "V_{DD}")):
        assert why(row, ours) == "agreed", (row, ours)


def test_two_names_swapped_are_told_whatever_they_are():
    text = "\n".join(f"{nm} {n} I/O" for n, nm in [("1", "SENSE"), ("2", "FB"), ("3", "EN"), ("4", "SS"), ("5", "GND"),
                                                    ("6", "VIN"), ("7", "SW"), ("8", "BOOT"), ("9", "PG"), ("10", "MODE")])
    pins = [("1", "SENSE"), ("2", "FB"), ("3", "SS"), ("4", "EN"), ("5", "GND"), ("6", "VIN"), ("7", "SW"), ("8", "BOOT"),
            ("9", "PG"), ("10", "MODE")]
    got = SC.check({3: text}, _pins(pins))
    assert got["status"] == "contradicted" and [(p[0], p[4]) for p in got["pins"]] == [("3", "swapped"), ("4", "swapped")], got


def test_another_packages_column_and_a_table_that_is_not_this_parts_say_nothing():
    # the first column is another package's: its names at these numbers are other pins
    two = "\n".join(f"{int(n) - 1} {n} {nm} I/O" for n, nm in G070_PINS)
    assert SC.check({3: two}, _pins(G070_PINS))["status"] == "agreed"
    assert SC.check({3: "\n".join(f"{int(n) - 1} {nm} I/O" for n, nm in G070_PINS)}, _pins(G070_PINS))["status"] == "unchecked"
    assert SC.check({3: "A page of text with 12 V and 3 A."}, _pins(G070_PINS))["status"] == "unchecked"
    # two versions of the part, one table each: the one the symbol is drawn for says nothing against it
    a = "Table 5. Pins of version A\n" + "\n".join(f"{n} {nm} I/O" for n, nm in G070_PINS) + "\n20 VDDIO2 S"
    b = a.replace("version A", "version B").replace("20 VDDIO2", "20 VDD")
    assert SC.check({3: a, 4: b}, _pins(G070_PINS, ("20", "VDD", "power_in", False)))["status"] == "agreed"


def test_a_table_that_prints_the_name_first_and_pins_named_like_balls():
    text = "VCC 20 20 Supply\nA1 2 19 I/O Channel 1\nA2 3 18 I/O Channel 2\nB1 4 17 I/O\nOE 1 16 I Output enable\nDIR 5 — I"
    pins = [("20", "VCC"), ("2", "A1"), ("3", "A2"), ("4", "B1"), ("1", "~{OE}"), ("5", "DIR")]
    got = SC.check({3: text}, _pins(pins))
    assert got["status"] == "agreed" and got["agree"] == 6 and got["column"] == 1, got


SYM = """(kicad_symbol_lib (symbol "X1" (property "Reference" "U") (property "Value" "X1")
 (symbol "X1_1_1" %s)))"""


def _chain(pins):
    from ecadlib import sexpr
    body = " ".join(f'(pin {t} line (at 0 {-2.54 * i} 0) (length 2.54){" (hide yes)" if h else ""} (name "{nm}") (number "{n}"))'
                    for i, (n, nm, t, h) in enumerate(pins))
    return [next(x for x in sexpr.parse(SYM % body) if isinstance(x, list) and x[0] == "symbol")]


def _part(monkeypatch, tmp_path, pins, lines, tried=(), **rec):
    """finish_part's symbol check on a part whose symbol an exact name match gave, its PDF in the datasheet folder."""
    folder = tmp_path / "sheets"
    folder.mkdir(exist_ok=True)
    if lines:
        (folder / "X1ABC.pdf").write_bytes(_placed_pdf([(60, 760 - 14 * i, ln) for i, ln in enumerate(["X1ABC microcontroller"] + lines)]))
    monkeypatch.setattr(L.K, "load_symbol", lambda ref, http, **k: (_chain(pins), ref))
    run = L.Run.__new__(L.Run)
    run.http, run.reader, run.rules, run.out = None, None, {"datasheet": {"folder": str(folder)}}, tmp_path / "out"
    run._kicad_args = (None, None)
    st = {"symbol": {"source": "kicad:MCU_X:X1", **rec}, "tried": list(tried), "verify": [], "found": {}}
    run.library_symbol_check(st, {"parameters": [{"name": "Manufacturer Part Number", "value": "X1ABC"}]}, {"mpn": "X1ABC"}, {})
    return st


@lite
def test_an_exact_name_symbol_is_held_with_the_pin_and_both_names(tmp_path, monkeypatch):
    rows = [f"{n} {nm} I/O FT" for n, nm in G070_PINS] + ["20 VDDIO2 S"]
    st = _part(monkeypatch, tmp_path, _pins(G070_PINS, ("20", "VDD", "power_in", False)), rows)
    assert len(st["verify"]) == 1, st
    assert "pin 20 is VDD in the symbol and VDDIO2 in the datasheet" in st["verify"][0]
    got = M.explain(st["verify"][0])
    assert got["code"] == "librarian.symbol_pins" and "MCU_X:X1" in got["text"] and "page 1" in got["text"] \
        and "pin 20 is VDD in the symbol and VDDIO2 in the datasheet" in got["text"], got
    st = _part(monkeypatch, tmp_path, _pins(G070_PINS, ("20", "VDDIO2", "power_in", False)), rows)
    assert not st["verify"] and any("nothing in the maker's pin table contradicts it" in t for t in st["tried"]), st
    st = _part(monkeypatch, tmp_path, _pins(G070_PINS, ("20", "NC/PA9", "no_connect", True)), rows[:-1] + ["20 PA9 I/O"])
    assert len(st["verify"]) == 1 and M.explain(st["verify"][0])["code"] == "librarian.symbol_pins", st     # said once
    # picked by a person, or confirmed against the PDF already: not asked
    wrong = _pins(G070_PINS, ("20", "VDD", "power_in", False))
    assert not _part(monkeypatch, tmp_path, wrong, rows, chosen=True)["verify"]
    assert not _part(monkeypatch, tmp_path, wrong, rows, tried=["kicad: MCU_X:X1 for X1ABC confirmed: its pins agree"])["verify"]


@lite
def test_a_port_pin_hidden_as_not_connected_holds_with_no_datasheet(tmp_path, monkeypatch):
    st = _part(monkeypatch, tmp_path, _pins(G070_PINS, ("37", "NC/PA9", "no_connect", True)), None)
    assert len(st["verify"]) == 1 and M.explain(st["verify"][0])["code"] == "librarian.symbol_hidden", st
    assert "pin 37 (NC/PA9)" in M.explain(st["verify"][0])["text"]
    st = _part(monkeypatch, tmp_path, _pins(G070_PINS, ("37", "NC", "no_connect", True), ("8", "GND", "passive", True)), None)
    assert not st["verify"], st


@lite
def test_the_check_runs_when_a_part_is_finished(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(L.Run, "library_symbol_check", lambda self, st, *a: seen.append(st))
    run = L.Run.__new__(L.Run)
    st = {"symbol": {"source": "kicad:MCU_X:X1"}, "footprint": None, "tried": [], "verify": [], "review": [], "found": {}, "hint_fp": ""}
    run.finish_part(st, {"name": "X1", "footprint": {"ref": "", "kicad": ""}, "symbol": {"ref": ""}, "parameters": []}, {}, {}, None)
    assert seen == [st]


# --- review of #473 (2026-12-22): four right symbols held, minutes lost on dead hosts --------------------------------

def test_a_pinout_drawings_lines_are_not_rows_of_a_table():
    # C8051F320's LQFP-32 drawing (the F321's symbol was held for it), ATtiny85's DIP drawing beside its QFN's
    lqfp = "P0.1 1 24 P1.2\nP0.0 2 23 P1.3\nGND 3 22 P1.4\nD+ 4 C8051F320 21 P1.5\n5 Top View 20 P1.6\nD-\nVDD 6 19 P1.7\nVBUS 8 17 P2.1"
    drawn, got = SC.drawings(lqfp.splitlines())
    assert drawn == {0, 1, 2, 3, 4, 6, 7} and got[0]["23"] == ["P1.3"] and got[0]["4"] == ["D+"], (drawn, got)
    assert SC.tables({1: lqfp}) == []
    two = "PB5 1 8 VCC\nPB3 2 7 PB2\nPB4 3 6 PB1\nGND 4 5 PB0\nQFN/MLF\nPB5 1 15 VCC\nPB3 2 14 PB2\nDNC 3 13 DNC\nPB4 5 11 PB0"
    assert [g.get("5") for g in SC.drawings(two.splitlines())[1]] == [["PB0"], ["PB4"]]
    # a table's columns: no one sum, or a type after the numbers
    assert not SC.drawings(["VDD 6 6 Power", "P0.4 30 26 D I/O", "P0.5 29 25 D I/O", "P0.6 28 24 D I/O"])[0]
    assert not SC.drawings(["A1 2 19 I/O", "A2 3 18 I/O", "B1 4 17 I/O"])[0]


def test_a_name_the_sheet_prints_for_the_pin_elsewhere_is_no_contradiction():
    named = [(str(n), f"PA{n}") for n in range(1, 9)]
    pins = _pins(named, ("9", "VSS", "power_in", False), ("10", "VDD", "power_in", False))
    rows = "Table 1. Pins\n" + "\n".join(f"{n} {nm} I/O FT" for n, nm in named) + "\n9 PF6 I/O FT\n10 PF7 I/O FT"
    assert [p[0] for p in SC.check({4: rows}, pins)["pins"]] == ["9", "10"]
    # STM32F030xC: the row is the x8's, the xC's own drawing has the supplies there
    draw = lambda a, b: "\n".join(f"{nm} {n} {21 - int(n)} PB{n}" for n, nm in named + [("9", a), ("10", b)])
    got = SC.check({3: draw("PF6", "PF7") + "\nFigure 2\n" + draw("VSS", "VDD"), 4: rows}, pins)
    assert got["status"] == "agreed", got
    assert SC.check({3: draw("PF6", "PF7"), 4: rows}, pins)["status"] == "contradicted"    # the x8's only: still told
    # BQ24004: the list of the N/C pins runs on in the next line; the row of the other versions; a sentence
    nc = _pins(named, ("9", "NC", "no_connect", True))
    base = "Table 1. Pins\n" + "\n".join(f"{nm} {n} I/O" for n, nm in named)
    assert SC.check({4: base + "\nSTAT2 9 O Status output 2"}, nc)["status"] == "contradicted"
    for odd in ("N/C 11, No connect. Leave floating\n9, 20\nSTAT2 9 O Status output 2",
                "STAT2 9 O Status display output 2 (for bq24005 and bq24006 only)",
                "STAT2 9 O Status output 2\nThese pins must be left floating. Pin 9 is N/C on bq24004PWP only."):
        assert SC.check({4: base + "\n" + odd}, nc)["status"] == "agreed", odd
    # a line far from the table ('PWP 8 34 C/W' is a package) is not one of its rows; one name drawn unconnected is one name
    assert SC.check({2: "PWP 9 thermal", 4: base}, nc)["status"] == "agreed"
    assert SC.check({4: base + "\nAT0 9 O RF"}, _pins(named, ("9", "AT0", "no_connect", False)))["status"] == "agreed"


class _Http:
    offline, min_interval, s = False, 0, None

    def __init__(self):
        self.log = []


def _quick_run(monkeypatch, tmp_path, answer, **cfg):
    """A Run whose links answer(url) -> (status, bytes); -> (run, the links asked)."""
    from ecadlib import datasheet as D
    monkeypatch.setattr(L.K, "load_symbol", lambda ref, http, **k: (_chain(_pins(G070_PINS)), ref))
    monkeypatch.setattr(D, "unsafe_download", lambda *a, **k: None)
    monkeypatch.setenv("ECADLIB_DOWNLOAD", "")
    asked = []

    def _get(self, url, timeout=60):
        asked.append(url)
        status, data, err = answer(url)
        return status, data, "", url, err, {}
    monkeypatch.setattr(D.PdfStore, "_get", _get)
    run = L.Run.__new__(L.Run)
    run.http, run.reader, run.rules, run.out = _Http(), None, {"datasheet": {"download": "plain", **cfg}}, tmp_path / "out"
    run._kicad_args = (None, None)
    return run, asked


def _ask(run, mpn, url, **st):
    st = {"symbol": {"source": "kicad:MCU_X:X1"}, "tried": [], "verify": [], "found": {}, **st}
    run.library_symbol_check(st, {"parameters": [{"name": "Manufacturer Part Number", "value": mpn}]},
                             {"mpn": mpn, "datasheet": url}, {})
    return st


def _sheet(mpn, *odd):
    return _placed_pdf([(60, 760 - 14 * i, s) for i, s in enumerate(
        [f"{mpn} microcontroller"] + [f"{n} {nm} I/O FT" for n, nm in G070_PINS] + list(odd))])


@lite
def test_a_dead_host_or_link_is_asked_once_in_a_run_and_the_note_says_so(tmp_path, monkeypatch):
    run, asked = _quick_run(monkeypatch, tmp_path, lambda u: (0, None, "ReadTimeout") if "dead" in u else (404, b"", None))
    for i in range(5):
        st = _ask(run, f"X1ABC{i}", f"https://dead.example.com/{i}.pdf")
        assert not st["verify"] and "not compared with the datasheet: no PDF from its links" in st["tried"][-1], st
    assert asked == ["https://dead.example.com/0.pdf"], asked
    for i in (0, 1, 0):                                # a 404 is the link's own: the host's next link is asked
        _ask(run, "X1ABC", f"https://gone.example.com/{i}.pdf")
    assert asked[1:] == ["https://gone.example.com/0.pdf", "https://gone.example.com/1.pdf"], asked


@lite
def test_the_time_for_this_checks_download_is_bounded(tmp_path, monkeypatch):
    from ecadlib import datasheet as D
    now = [1000.0]
    monkeypatch.setattr(D.time, "monotonic", lambda: now[0])
    waits = []
    run, asked = _quick_run(monkeypatch, tmp_path, lambda u: None)

    def slow(self, url, timeout=60):
        asked.append(url)
        waits.append(timeout)
        now[0] += timeout
        return 0, None, "", url, "ReadTimeout", {}
    monkeypatch.setattr(D.PdfStore, "_get", slow)
    urls = [f"https://h{i}.example.com/x.pdf" for i in range(5)]
    monkeypatch.setattr(D, "datasheet_urls", lambda *a: [(u, "x") for u in urls])
    _ask(run, "X1ABC", urls[0])
    assert sum(waits) <= D.QuickStore.BUDGET_S and len(asked) == 2, (waits, asked)
    assert D.seconds_left(60) == 60                    # the limit ends with this check


@lite
def test_only_a_part_nothing_else_holds_is_downloaded_for(tmp_path, monkeypatch):
    run, asked = _quick_run(monkeypatch, tmp_path, lambda u: (200, _sheet("X1ABC", "20 NC"), None))
    url = "https://example.com/x.pdf"
    for held in ({"verify": ["held for its land"]}, {"footprint": None}):
        assert "held anyway" in _ask(run, "X1ABC", url, **held)["tried"][-1] and not asked, asked
    assert any("nothing in the maker's pin table contradicts" in t for t in _ask(run, "X1ABC", url)["tried"])
    assert asked == [url]
    # on hand now: a held part is compared with it, offline too, and nothing is asked
    run.http.offline = True
    monkeypatch.setattr(L.K, "load_symbol", lambda ref, http, **k: (_chain(_pins([("31", "PA1")] + G070_PINS[1:])), ref))
    st = _ask(run, "X1ABC", url, verify=["held for its land"])
    assert len(st["verify"]) == 2 and "pin 31 is PA1 in the symbol and PB11" in st["verify"][1] and asked == [url], st


@lite
def test_an_assistants_pdf_only_looked_at_for_a_contradiction_asks_no_vouching(tmp_path, monkeypatch):
    from ecadlib import ds_assistant as DA
    run, asked = _quick_run(monkeypatch, tmp_path, lambda u: (404, b"", None), reader="assistant")
    f = DA.pdf_folder(DA.root(run.out))
    f.mkdir(parents=True)
    (f / "X1ABC.pdf").write_bytes(_sheet("X1ABC"))
    st = _ask(run, "X1ABC", "https://example.com/x.pdf")
    assert not st["verify"] and any("contradicts it" in t for t in st["tried"]) and not asked, st
    monkeypatch.setattr(L.K, "load_symbol", lambda ref, http, **k: (_chain(_pins([("31", "PA1")] + G070_PINS[1:])), ref))
    st = _ask(run, "X1ABC", "https://example.com/x.pdf")
    assert len(st["verify"]) == 1 and "pin 31 is PA1" in st["verify"][0], st


@lite
def test_too_few_names_to_compare_is_said(tmp_path, monkeypatch):
    run, asked = _quick_run(monkeypatch, tmp_path, lambda u: (404, b"", None))
    monkeypatch.setattr(L.K, "load_symbol", lambda ref, http, **k: (_chain(_pins(G070_PINS[:3])), ref))
    st = _ask(run, "X1ABC", "https://example.com/x.pdf")
    assert not asked and "too few to know its pin table by" in st["tried"][-1], st


@lite
def test_a_three_pin_symbol_drawn_after_another_makers_part_says_so(tmp_path):
    # audit 2026-12-21, P8: Nexperia's 2N7002 went out with the pin order of onsemi's and no word about it
    run = L.Run.__new__(L.Run)
    run.http = None
    keep, L.K.load_symbol = L.K.load_symbol, lambda ref, http, **k: (_chain(_pins(G070_PINS[:3])), ref)
    try:
        def ask(ours, theirs="onsemi", listed=""):
            st = {"symbol": {"source": "kicad:Transistor_FET:2N7002"}, "sym_maker": theirs, "tried": [], "verify": [], "review": []}
            run.library_symbol_check(st, {"parameters": []}, {"manufacturer": ours}, {"src_manufacturer": listed})
            assert not st["verify"], st
            return st["review"]
        assert ask("Nexperia") == ["pins: KiCad drew 2N7002 after onsemi's part and this one is Nexperia's: nothing compared "
                                   "their pin order, which makers of one number nearly always share"]
        assert ask("", listed="JSCJ") and not ask("onsemi") and not ask("ON Semiconductor") and not ask("") and not ask("Nexperia", theirs="")
    finally:
        L.K.load_symbol = keep
def test_a_footnote_mark_is_not_part_of_the_pin_row():
    """BMI088 prints '1* INT2 ...' and ESP32-S3 'IO47 c 24 I/O/T ...': the star and the lone letter hid pins 1, 12, 13, 16 and
    24, 25, 28-30, 32-41 from the check (new-chip test 12-22); they are read as pin 1 and as IO47 on pin 24."""
    assert SC._row("1* INT2 Digital I/O Interrupt pin 2 (accel int #2) INT2 INT2") == ("num", ["1"], "INT2")
    assert SC._row("12* INT3 Digital I/O Interrupt pin 3 (gyro int #1) INT3 INT3") == ("num", ["12"], "INT3")
    assert SC._row("IO47 c 24 I/O/T SPICLK_P_DIFF,GPIO47, SUBSPICLK_P_DIFF") == ("name", ["24"], "IO47")
    assert SC._row("2 NC -- -- GND GND") == ("num", ["2"], "NC")                  # unchanged
    assert SC._row("IO4 4 I/O/T RTC_GPIO4, GPIO4") == ("name", ["4"], "IO4")


def test_a_lone_small_letter_that_is_a_pin_name_is_kept():
    """Transistors and displays name pins 'e', 'b', 'c', 'g': after a bare number the letter is the pin's name, not a mark;
    and 'x' in a size ('10 x 10 x 14') is never one (review of #494)."""
    assert SC._unmark(["1", "e", "10", "g"]) == ["1", "e", "10", "g"]
    assert SC._unmark(["1", "b", "2", "c", "3", "e"]) == ["1", "b", "2", "c", "3", "e"]
    assert SC._unmark(["2", "c", "7", "VCC"]) == ["2", "c", "7", "VCC"]
    assert SC._unmark(["10", "x", "10", "x", "14"]) == ["10", "x", "10", "x", "14"]
    assert SC._unmark(["IO47", "c", "24", "I/O/T"]) == ["IO47", "24", "I/O/T"]       # a mark after a name is still dropped
    assert SC._unmark(["1*", "INT2"]) == ["1", "INT2"]
