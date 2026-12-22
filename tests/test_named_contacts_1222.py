"""KiCad connectors whose contacts are named, not numbered, are not held for "no pad numbered 1" (non-chip run 2026-12-22).

A 3.5 mm jack has pads T, TN, S, R; a 6-pin USB-C has A5, A9, A12, B5, B9, B12. There is no pad 1 to find. The symbol's pins are the
same names: when they match the pads exactly the check passes. A missing pin 1 on a numbered part, or a pad the symbol lacks, still holds."""
from ecadlib import release_check as RC

JACK = ["T", "TN", "S", "R", "", "MP1"]
USBC = ["A5", "A9", "A12", "B5", "B9", "B12", "SH"]


def _names(nums):
    return {n: n for n in nums if n}


def test_jack_and_usb_c_pads_named_as_the_symbol_pins_pass():
    assert RC._named_contacts(JACK, _names(["T", "TN", "S", "R"]))
    assert RC._named_contacts(USBC, _names(USBC))


def test_a_pad_the_symbol_lacks_or_a_pin_without_a_pad_holds():
    assert not RC._named_contacts(JACK + ["X"], _names(["T", "TN", "S", "R"]))
    assert not RC._named_contacts(JACK, _names(["T", "TN", "S", "R", "Y"]))


def test_numbered_parts_without_pin_1_still_hold():
    assert not RC._named_contacts(["2", "3", "4"], _names(["2", "3", "4"]))
    assert not RC._named_contacts(["T"], {})


def test_usb_c_subsets_and_bump_grids_without_a1_need_no_pin_1():
    from ecadlib import footprint_adv as FA, footprint_check as FC
    assert FA.no_pin_one_needed(USBC)                             # a 6-pin USB-C (UJC-HP-3-SMT-TR: A5 A9 A12 B5 B9 B12)
    assert FA.no_pin_one_needed(["A2", "A3", "B1", "C2", "C3"] + ["A3"])  # 5 bumps, A1 left out (BAL-NRF01D3)
    assert RC._has_pin1(USBC)


def test_a_jack_or_a_numbered_part_still_has_no_pin_1():
    from ecadlib import footprint_adv as FA
    assert not FA.no_pin_one_needed(["G", "R1", "S1", "T1"])
    assert not FA.no_pin_one_needed(["2", "3", "4", "5"])
    assert not FA.no_pin_one_needed(["A2", "A3", "A4", "A5"])     # a row of bumps with no column 1
    assert not FA.no_pin_one_needed(["A5", "A9", "A12", "A4"])    # all row A: not a USB-C (no B row)


def test_a_castellated_module_at_1_1_mm_pitch_may_have_0_8_mm_terminals():
    from ecadlib import datasheet as DS
    spec = {"package_type": "qfn", "pitch": 1.1, "pin_count": 18, "terminal_width": 0.8}
    assert DS._lead_vs_pitch(spec) == []                          # TESEO-LIV3R: LCC-18, castellation 0.8 mm
    assert DS._lead_vs_pitch({**spec, "terminal_width": 1.0})     # twice the width: still implausible
    assert DS._lead_vs_pitch({**spec, "pitch": 0.5, "pin_count": 32, "terminal_width": 0.45})  # fine pitch: as before


def test_an_unusual_pitch_the_pad_table_places_is_no_unit_slip():
    from ecadlib import datasheet as DS
    pads = [{"number": "1", "x": 0, "y": 0}, {"number": "2", "x": 6.7, "y": 0}]
    assert DS._placed_pitch({"pad_table": {"pads": pads}}, 6.7)    # Molex 5219 (15-31-1026): pitch 6.7, pads 6.7 apart
    assert not DS._placed_pitch({"pad_table": {"pads": pads}}, 6.5)
    assert not DS._placed_pitch({}, 6.7)


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
