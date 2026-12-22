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


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
