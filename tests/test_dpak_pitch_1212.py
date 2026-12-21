"""ST prints the DPAK / D2PAK lead pitch as 2.28 (STD25NF20, e 2.28 typ). The self-check's list had 2.29, 0.01 away
and past its tolerance, so a correct read of the part was sent back for a wider read (free 30-part batch 2026-12-12)."""
from ecadlib import datasheet as D


def test_the_dpak_pitch_as_st_prints_it_is_standard():
    for pitch in (2.28, 2.286, 2.29):
        review = []
        D.self_check({"pitch": pitch}, {"pins": []}, review)
        assert review == [], (pitch, review)


def test_a_pitch_near_it_is_still_questioned():
    for pitch in (2.2, 2.4):
        review = []
        D.self_check({"pitch": pitch}, {"pins": []}, review)
        assert [r for r in review if "not a standard pitch" in r], (pitch, review)
