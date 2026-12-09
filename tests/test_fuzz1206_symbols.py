"""2026-12-06 property-based hunt (symbol generation and pin layout rules): counterexamples found by fuzzing, as plain
regression tests.
Run:  python3 -m tests.run_all test_fuzz1206_symbols"""
import tempfile
from pathlib import Path

from tests.fixtures_lite import lite  # noqa: F401  (the suite's convention)


def _pins(names):
    return [{"num": str(i + 1), "name": n, "type": "ground" if "GND" in n or "VSS" in n else "power_in" if n[:1] in "VP" else "io"}
            for i, n in enumerate(names)]


def _drawn(sym):
    return {pr[1]["num"]: (pr[3], pr[4], pr[1].get("net"), bool(pr[1].get("hidden"))) for pr in sym["prims"] if pr[0] == "pin"}


def test_supply_side_suffix_is_not_an_active_low_mark_when_stacking():
    """A supply's side letter (VCC_B of a level shifter, GND_B of an isolator, PVDD_L of a stereo amplifier) was read as
    an active-low suffix and dropped: with [symbols] stack_power = "hide" the second GND_B pin was a hidden pin on the
    net GND (the isolated ground joined to the board's ground, design-wide), and with "stack" VCC and VCC_B were
    drawn on one pin end, which Altium joins. The symbol check called both clean."""
    from ecadlib import altium_lib as AL, symbol_layout as SL
    hide, stack = {"symbols": {"stack_power": "hide"}}, {"symbols": {"stack_power": "stack"}}
    for a, b in (("GND_A", "GND_B"), ("VCC_A", "VCC_B"), ("PVDD_R", "PVDD_L"), ("VDD_P", "VDD_N")):
        got = _drawn(AL.ic_symbol("P", _pins([a, a, b, b, "IO1", "IO2"]), rules=hide))
        assert got["2"][2:] == (a, True) and got["4"][2:] == (b, True), (a, b, got)        # hidden on its own net
        assert got["1"][:2] != got["3"][:2], (a, b, got)
    for a, b in (("VCC", "VCC_B"), ("GND", "GND_B"), ("VDD", "VDD_L"), ("VDD", "VDD_N")):
        for rules in (hide, stack):
            sym = AL.ic_symbol("P", _pins([a, b, "IO1", "IO2"]), rules=rules)
            got = _drawn(sym)
            assert got["1"][:2] != got["2"][:2] and not got["2"][3], (a, b, rules, got)     # two rails: two pin ends
            assert SL.check(sym) == [], (a, b, SL.check(sym))
        assert SL.stack_key(a) != SL.stack_key(b) and not SL.same_signal(a, b), (a, b)
        assert SL.shared_numbers([{"num": "7", "name": a}, {"num": "7", "name": b}]), (a, b)   # R-SY-3: two rails, one pad
        # two different rails drawn on one spot are an overlap, not a stack
        clash = {"name": "P", "prims": [("rect", 0, 0, 40, -20), ("pin", {"num": "1", "name": a}, "top", 20, 0, 30),
                                        ("pin", {"num": "2", "name": b}, "top", 20, 0, 30)]}
        assert any("overlap at" in p for p in SL.check(clash)), (a, b)
    # what stacked before still stacks: instances of one supply, and the same name twice
    for names in (["VDD_1", "VDD_2", "VDD_3"], ["VSS", "VSS", "VSS"], ["VDD", "VDD_1", "VDD_2"], ["GND_B", "GND_B", "GND_B"]):
        got = _drawn(AL.ic_symbol("P", _pins(names + ["IO1", "IO2"]), rules=stack))
        assert got["1"][:2] == got["2"][:2] == got["3"][:2], (names, got)
    # an active-low signal's notations are still one signal
    assert SL.same_signal("RESET_N", "~{RESET}") and SL.same_signal("CS#", "CS_B") and SL.shared_numbers(
        [{"num": "3", "name": "RESET_N"}, {"num": "3", "name": "~{RESET}"}]) == []


def test_numbering_hold_holds_two_swapped_numbered_signals():
    """The swapped-pads hold let a pair through when the two pins' names differ only by an index after a separator:
    a generated footprint with pads 15 and 16 swapped was released when they are IN_1 / IN_2, OUT_1 / OUT_2 or
    GPIO_1 / GPIO_2 (two signals on each other's pads), or VDD_18 / VDD_33 (two rails). Only one supply's instances
    (VDD_1 / VDD_2 of VDD_1..n), the same name twice and two unconnected pins are interchangeable."""
    from ecadlib import release_check as RC
    from tests import test_review1110_fpgen as TFP
    text, _ = TFP.F.build(TFP.soic(16, (15, 16, 14, 13, 12, 11, 10, 9)))
    gen = "datasheet:https://example.com/x.pdf"

    def hold(a, b, **more):
        names = dict({str(i): f"P{i}" for i in range(1, 17)}, **{"15": a, "16": b}, **more)
        return RC.numbering_hold(text, gen, names)
    for a, b in (("IN_1", "IN_2"), ("OUT_1", "OUT_2"), ("GPIO_1", "GPIO_2"), ("SDA_1", "SDA_2"), ("D-1", "D-2"),
                 ("VDD_18", "VDD_33"), ("VCC", "VCC_B"), ("VCCIO_0", "VCCIO_1")):
        h = hold(a, b)
        assert h and "pads 15 and 16 are swapped" in h, (a, b, h)
    for a, b in (("GND", "GND"), ("VDD_1", "VDD_2"), ("VSS", "VSS_2"), ("NC", "NC_2"), ("RESET_N", "~{RESET}"), ("IN_1", "IN_1")):
        assert hold(a, b) is None, (a, b, hold(a, b))
    assert hold("VDD_2", "VDD_3", **{"1": "VDD_1", "2": "VDD_4"}) is None      # instances 1..4 of one supply


def test_shared_numbers_flags_two_word_names_and_complementary_outputs():
    """One pad, two signals (R-SY-3) compared the names' first word with the overbar dropped: 'Drain 1' and 'Drain 2'
    (a dual MOSFET), 'IO 1' / 'IO 2', 'OUT A' / 'OUT B', 'VDD (3.3V)' / 'VDD (1.8V)' and a flip-flop's Q / ~{Q} on
    one pin number passed the release check, and unique_pins dropped the second pin from a re-laid-out symbol."""
    from ecadlib import symbol_layout as SL
    pins = lambda a, b: [{"num": "5", "name": a}, {"num": "5", "name": b}]
    for a, b in (("Drain 1", "Drain 2"), ("IO 1", "IO 2"), ("OUT A", "OUT B"), ("VDD (3.3V)", "VDD (1.8V)"),
                 ("A(1)", "A(2)"), ("Q", "~{Q}"), ("Q", "Q\u0305"), ("Y", "Y\\"), ("OE", "/OE")):
        assert SL.shared_numbers(pins(a, b)), (a, b)
        assert len(SL.unique_pins(pins(a, b))) == 2, (a, b)
    # one signal written two ways, or one pad's name with and without its second function, is still one signal
    for a, b in (("~{RESET}", "RESET#"), ("R\\E\\S\\E\\T\\", "/RESET"), ("RESET_N", "RESET_B"), ("PA9/USART1_TX", "PA9/I2C1_SCL"),
                 ("PA9", "PA9/USART1_TX"), ("SDA", "SDA/WP"), ("NC", "N/C"), ("EP", "EP (GND)"), ("GND", "GND (EP)"),
                 ("VSS", "VSS_2"), ("Vin", "VIN"), ("Drain 1", "DRAIN  1")):
        assert SL.shared_numbers(pins(a, b)) == [], (a, b, SL.shared_numbers(pins(a, b)))


def test_schlib_read_back_keeps_the_shown_pin_of_a_stack_shown():
    """A KiCad symbol whose hidden stacked pin is listed before the pin it is stacked on (hidden passive VDD pin 1,
    then the shown power_in VDD pin 2): read back from the released .SchLib (the KiCad export offline, or when the
    source changed), the first pin at the spot was taken for the shown one, so pin 2 came back a HIDDEN power_in pin,
    which KiCad joins to the net named VDD design-wide whatever the pin is wired to."""
    from ecadlib import altium_lib as AL, kicad_import as K, kicad_export as X, sexpr
    fx = '(effects (font (size 1.27 1.27)))'
    src = f"""(kicad_symbol_lib (symbol "U" (pin_names (offset 1.016)) (property "Reference" "U" (at 0 0 0)) (property "Value" "U" (at 0 0 0))
 (symbol "U_0_1" (rectangle (start -5.08 5.08) (end 5.08 -5.08) (stroke (width 0.254) (type default)) (fill (type background))))
 (symbol "U_1_1"
  (pin passive line (at 0 7.62 270) (length 2.54) hide (name "VDD" {fx}) (number "1" {fx}))
  (pin power_in line (at 0 7.62 270) (length 2.54) (name "VDD" {fx}) (number "2" {fx}))
  (pin passive line (at 0 7.62 270) (length 2.54) hide (name "VDD" {fx}) (number "5" {fx}))
  (pin input line (at -7.62 0 0) (length 2.54) (name "A" {fx}) (number "3" {fx}))
  (pin power_in line (at 0 -7.62 90) (length 2.54) (name "GND" {fx}) (number "4" {fx})))))"""
    ks = sexpr.parse(src, keep_quotes=True)[1]
    conv = K.convert_symbol([ks], "U", None, [], None, [])
    with tempfile.TemporaryDirectory() as d:
        AL.write_schlib(Path(d, "u.SchLib"), [conv])
        back = X.symbol_from_schlib(Path(d, "u.SchLib"), "U", [])
    got = {str(sexpr.first(p, "number")[1]): (p[1], "hide" in p) for u in sexpr.find(back, "symbol") for p in sexpr.find(u, "pin")}
    assert got == {"1": ("passive", True), "2": ("power_in", False), "5": ("passive", True), "3": ("input", False),
                   "4": ("power_in", False)}, got


@lite
def test_symbol_cli_refuses_a_bad_pin_list_in_plain_words(tmp_path):
    """`ecadlib symbol` on a JSON pin list with a pin without a number, a null name or entries that are not pins, a
    pin number Altium cannot store or a symbol name with '|' ended in "internal error ... looks like a bug in ecadlib"
    (ValueError / TypeError / AttributeError). They are the user's input: one plain line (PinListError), no file."""
    import json
    from ecadlib import symbol_layout as SL
    bad = {"nonum.json": [{"name": "A"}], "notpins.json": [1, 2], "notlist.json": {"pins": "1,2,3"}, "nopins.json": {"name": "X"}, "number.json": 7,
           "pipe.json": {"name": "a|b", "pins": [{"num": "1", "name": "A"}]},
           "greek.json": [{"num": "\u03b1", "name": "VCC"}, {"num": "2", "name": "GND"}]}
    for fn, d in bad.items():
        (tmp_path / fn).write_text(json.dumps(d), encoding="utf-8")
        out = tmp_path / (fn + ".SchLib")
        try:
            SL.main([str(tmp_path / fn), "-o", str(out)])
            raise AssertionError(f"{fn}: no error")
        except ValueError as e:                     # PinListError, or a plain error of its own (main's Unstorable)
            assert (isinstance(e, SL.PinListError) or getattr(type(e), "plain_error", False)) and str(e) \
                and not out.exists(), (fn, e)
    (tmp_path / "greek.csv").write_text("num,name\n\u03b1,VCC\n2,GND\n", encoding="utf-8")
    try:
        SL.main([str(tmp_path / "greek.csv"), "-o", str(tmp_path / "g.SchLib")])
        raise AssertionError("no error")
    except ValueError as e:
        assert (isinstance(e, SL.PinListError) or getattr(type(e), "plain_error", False)) and "pin number" in str(e), e
    # a null / missing name or type is an unnamed passive pin, a number given as a JSON number is that number
    (tmp_path / "ok.json").write_text(json.dumps([{"num": 1, "name": None, "type": None}, {"num": 2}, {"num": "3", "name": "A"}]))
    assert SL.main([str(tmp_path / "ok.json"), "-o", str(tmp_path / "ok.SchLib")]) == 0
    from ecadlib import altium_lib as AL
    got = sorted((r["num"], r["name"]) for r in AL.read_schlib(tmp_path / "ok.SchLib")[1][0]["records"] if r.get("RECORD") == "2")
    assert got == [("1", ""), ("2", ""), ("3", "A")], got


if __name__ == "__main__":
    import sys
    from tests import run_all
    sys.exit(run_all.main(["test_fuzz1206_symbols"]))
