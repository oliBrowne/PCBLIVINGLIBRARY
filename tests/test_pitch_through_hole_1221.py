"""A through-hole part's pitch may be wider than 5 mm (2026-12-21).

KBU4A (Vishay case style KBU datasheet, outline: lead spacing 0.180-0.220 in, 0.2 in nominal): the 12-08 paid read gave
5.08 mm and sanity() held it as "pitch: 5.08 mm is implausible (unit mislabelled?)" because every family was capped at
5 mm. Bridge rectifiers (KBU 5.08), terminal blocks (5.0 to 10.16), relays and power connectors run past it. SMD and
leaded-IC families keep the cap (their pitch never passes 2.54 mm), and a pitch in the wrong unit is still caught."""
from ecadlib import datasheet as D


def lines(t, pitch):
    review = []
    D.sanity({"name": "X", "package_type": t, "pin_count": 4, "pitch": pitch}, review)
    return [r for r in review if r.startswith("pitch:")]


def test_a_header_built_from_its_pitch_alone_keeps_the_cap():
    assert lines("pin_header", 5.08)                  # a 5.00 series read as its 5.08 sister (tests/test_attack_1222)


def test_a_5_08_pitch_is_fine_for_a_through_hole_family():
    for t in ("connector", "custom"):
        assert not lines(t, 5.08), t
        assert lines(t, 10.16), t                     # (others stay flagged: tests/test_unresolved_notes_1206)
        assert lines(t, 6.0), t                       # no real pitch: still a unit slip


def test_a_mislabelled_pitch_is_still_caught():
    assert lines("pin_header", 64.5)                  # 2.54 "in" read as mm
    assert lines("connector", 0.1)                    # 0.1 in read as mm


def test_smd_families_keep_their_cap():
    for t in ("gullwing", "qfn", "qfp", "chip"):
        assert lines(t, 5.08), t
