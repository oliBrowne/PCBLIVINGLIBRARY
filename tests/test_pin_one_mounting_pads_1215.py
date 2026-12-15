"""A mounting or shield pad is never pin 1 (review 2026-12-15).

#398 let a connector whose contacts are lettered as printed (a SIM socket's C1, C2, C3, C5, C6, C7) have its pin 1 at
the first lettered contact, when most pads share the letter. Mounting pads share a letter prefix too, so a footprint
with pins 2 and 3 and mounting pads MP1, MP2, MP3 passed the footprint check's and the release check's "no pad
numbered 1" on MP1. Mounting and shield pads (footprint_adv.MOUNT) are no pins: never pin 1, and not counted.
python3 -m tests.run_all test_pin_one_mounting_pads_1215"""
from ecadlib import footprint_adv as FA, footprint_check as FC, release_check as RC

PADS = [("2", 0, 0), ("3", 2.54, 0), ("MP1", -3, 3), ("MP2", 5.54, 3), ("MP3", 1.27, 4)]


def _mod(pads):
    body = "\n".join(f'  (pad "{n}" smd rect (at {x} {y}) (size 1.2 1.6) (layers "F.Cu" "F.Paste" "F.Mask"))'
                     for n, x, y in pads)
    edge = lambda a, b: f'  (fp_line (start {a[0]} {a[1]}) (end {b[0]} {b[1]}) (stroke (width 0.05) (type solid)) ' \
                        '(layer "F.CrtYd"))'
    box = [(-5, -2), (8, -2), (8, 6), (-5, 6)]
    return '(footprint "X" (layer "F.Cu")\n' + "\n".join(edge(box[i], box[(i + 1) % 4]) for i in range(4)) + \
        "\n" + body + "\n)"


def test_mounting_pads_are_never_pin_1():
    assert FA.pin_one([n for n, _, _ in PADS]) is None
    assert FA.pin_one(["2", "3", "SH1", "SH2", "SH3", "SH4"]) is None
    assert [i for i in FC.check(_mod(PADS)) if i[1] == "pin1"], "a footprint with no pin 1 passed"
    assert not RC._has_pin1([n for n, _, _ in PADS])


def test_a_sim_socket_beside_its_mounting_pads_still_has_c1():
    assert FA.pin_one(["C1", "C2", "C3", "C5", "C6", "C7", "CD1", "CD2", "MP1", "MP2"]) == "C1"
    assert FA.pin_one(["1", "2", "MP1", "MP2"]) == "1"


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
