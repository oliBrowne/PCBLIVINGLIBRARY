"""A tact switch whose read says its joined contacts as two whole pairs (TL3342, PTS645, 2026-12-24): KiCad's own numbers of
the same land must join the same pads. Plain functions: python3 -m tests.run_all test_switch_pairs_1224"""
from ecadlib import librarian as L


def joins(note, names="1234"):
    return L.noted_joins({"symbol": {"pins": [{"num": n, "name": s} for n, s in zip("1234", names)]}, "sidecar": {"notes": [note]}})


def test_joined_contacts_said_as_two_pairs():
    pairs = [["1", "2"], ["3", "4"]]
    assert joins("Schematic: pins 1 and 2 are common, pins 3 and 4 are common; the switch closes between the two pairs.") == pairs
    assert joins("Schematic: 1-2 are one terminal, 3-4 the other.") == pairs
    assert joins("Schematic: 1-3 are one terminal, 2-4 the other.") == [["1", "3"], ["2", "4"]]      # then KiCad's land says no
    for bad in ("pins 1 and 2 are common, pins 2 and 3 are common", "1-2 are one terminal, 3-4 the other when pressed",
                "pins 1 and 2 are common", "1-2 are one terminal, 3-4 the other; pins 1-3 are connected", "pads 1-2 and 3-4"):
        assert joins(bad) == [], bad
    assert joins("1-2 are one terminal, 3-4 the other", ("1", "2", "3", "LED")) == []


def switch_land(numbers, y=1.9):
    at = ((-3.15, y), (3.15, y), (-3.15, -y), (3.15, -y))
    return '(footprint "X" (layer "F.Cu")\n' + "".join(f'  (pad "{n}" smd rect (at {x} {v}) (size 1.7 1) (layers "F.Cu"))\n'
                                                        for n, (x, v) in zip(numbers, at)) + ")\n"


def test_kicads_numbers_refuse_a_wrong_pair():
    agree = lambda note, read="1234": L.grouped_lands_agree(switch_land(read), switch_land("1122"), joins(note))[0]
    assert agree("1-2 are one terminal, 3-4 the other")
    assert not agree("1-3 are one terminal, 2-4 the other") and not agree("1-4 are one terminal, 2-3 the other")
    assert not agree("1-2 are one terminal, 3-4 the other", "1324")           # two pads swapped in the read's land
