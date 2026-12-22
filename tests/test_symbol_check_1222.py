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
