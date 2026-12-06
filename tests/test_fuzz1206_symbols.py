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


if __name__ == "__main__":
    import sys
    from tests import run_all
    sys.exit(run_all.main(["test_fuzz1206_symbols"]))
