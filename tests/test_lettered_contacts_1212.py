"""A connector whose contacts are lettered as printed has a pin 1 (MCP test 2026-12-12).

Molex 47553-2001 is a SIM socket. Its contacts are printed C1, C2, C3, C5, C6, C7, with a card-detect pair CD1, CD2. An
honest read that kept those names was refused as "no pad numbered 1 (or A1)". A read renumbered 1..8 to get past that
then disagreed with the check read, which kept the printed names, so no honest pair of reads could build the part.
C1 is now pin 1 when most pins share the letter C and it starts at 1. A jack's G, R1, S1, T1 still has none."""
from ecadlib import footprint_adv as FA, footprint_check as FC, release_check as RC

SIM = ["C1", "C2", "C3", "C5", "C6", "C7"]


def _spec(names):
    pads = [{"number": n, "x": (i % 3) * 2.54, "y": (i // 3) * 3.0, "w": 1.0, "h": 1.6} for i, n in enumerate(names)]
    return {"name": "SIM_TEST", "package_type": "connector", "pin_count": len(names),
            "pad_table": {"unit": "mm", "view": "top", "origin": "center", "pads": pads}}


def test_a_sim_sockets_c1_is_pin_1():
    assert FA.pin_one(SIM + ["CD1", "CD2"]) == "C1"
    errs = [p for p in FA.check_pad_table(_spec(SIM + ["CD1", "CD2"])) if p["level"] == "error"]
    assert not errs, errs


def test_the_built_footprint_passes_the_pin_1_check():
    text = FA.build(_spec(SIM + ["CD1", "CD2"]))
    text = text[0] if isinstance(text, tuple) else text
    issues = FC.check(text)
    assert not [i for i in issues if i[1] == "pin1" and "no pad numbered 1" in i[2]], issues
    assert RC._has_pin1(SIM + ["CD1", "CD2"])


def test_without_a_shared_prefix_there_is_still_no_pin_1():
    assert FA.pin_one(["G", "R1", "S1", "T1"]) is None
    errs = [p["message"] for p in FA.check_pad_table(_spec(["G", "R1", "S1", "T1"])) if p["level"] == "error"]
    assert any("no pad numbered 1" in m for m in errs), errs
    assert FA.pin_one(["C2", "C3", "C5"]) is None               # lettered, but nothing is the first contact


def test_numbered_and_ball_pads_are_as_before():
    assert FA.pin_one(["2", "1", "3"]) == "1" and FA.pin_one(["B1", "A1", "A2"]) == "A1"
    assert not RC._has_pin1(SIM, ["1"])                         # a rules file that names pin 1 itself is followed


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
