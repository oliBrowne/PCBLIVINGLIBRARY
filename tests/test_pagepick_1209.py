"""Page picking and the reads it asks for, round 2 (independent review of 2026-12-09). Each test is a general rule,
shown on the kind of datasheet or answer that exposed it, with the cases that must not change next to it. The page
texts are SYNTHETIC, laid out like the makers' pages, not copies.
    python3 -m tests.run_all test_pagepick_1209"""
import copy

from ecadlib import datasheet as D
from tests import test_datasheet as TD


# ---------------------------------------------------------------- a package name's pin count after its outline number
def test_a_family_word_glued_to_its_outline_number_still_gives_the_pin_count():
    # Infineon's PG-SOT223-4, Diodes' U-DFN2020-6, ADI's "14-Terminal LGA (CC-14-1)": the word before the count is the
    # family with its body or outline digits, so the count is the package's (round 1 dropped it: no self-check)
    for name, n in (("PG-SOT223-4", 4), ("PG-TO252-3", 3), ("PG-TO220-3", 3), ("U-DFN2020-6", 6),
                    ("X1-DFN1006-2", 2), ("X2-DFN0603-2", 2), ("W-DFN3020-8", 8), ("V-DFN3030-8", 8),
                    ("U-QFN3030-16", 16), ("14-Terminal LGA (CC-14-1)", 14), ("PG-TSDSON-8", 8),
                    ("PowerPAK-SO-8_Single", 8), ("SOIC-8_3.9x4.9mm_P1.27mm", 8)):
        assert D.name_facts(name)["count"] == n, (name, D.name_facts(name)["count"])
    e = copy.deepcopy(TD.GOOD)                       # and a read that says another pin count is still caught
    e["package"]["name"] = "U-DFN2020-6"
    assert any("says 6 pins" in r for r in D.process(e, "TESTPART", "u")["needs_review"])


def test_a_product_or_series_number_after_words_that_are_no_package_is_still_no_pin_count():
    for name in ("ESP32-C3-MINI-1_13.2x16.6mm", "ESP32-WROOM-32", "ESP32-S3-WROOM-1", "ESP-WROOM-02", "WE-PD-1050",
                 "IHLP-1616BZ-11", "Crystal-SMD-3225-4", "BAT54-E3-08", "AP7361C-33E-13", "MF-MSMF050-2",
                 "NX3225GA-16.000M-STD-CRG-2", "XPEBWT-L1-0000-00E51", "IND-2.2UH-VLS3015CX-2R2M-1", "LB Q39G-L2N2-35-1",
                 "MLX90614ESF-BAA-000-TU", "ECS-2520MV-250-BN-TR"):
        assert D.name_facts(name)["count"] is None, (name, D.name_facts(name)["count"])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
