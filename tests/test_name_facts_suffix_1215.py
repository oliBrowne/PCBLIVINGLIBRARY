"""A part number's trailing suffix is not a pin count.

MCP test 2026-12-15: the read named ESP32-S3-MINI-1 (65 pads) by its module name, and name_facts took the trailing
"-1" for a count, so the review said "self-check: name ESP32-S3-MINI-1 says 1 pins, pin_count is 65". ESP32-WROOM-32
said 32 (the module has 38). A package name puts its count straight after the family word."""
from ecadlib import datasheet as D


def test_a_module_name_gives_no_count_and_package_names_still_do():
    for name in ("ESP32-S3-MINI-1", "ESP32-WROOM-32", "ESP-WROOM-32", "ESP32-C3-MINI-1U"):
        assert D.name_facts(name)["count"] is None, name
    for name, n in (("SOIC-8", 8), ("SOIC-8_3.9x4.9mm_P1.27mm", 8), ("QFN-32", 32), ("DIP-8-N6", 8),
                    ("SOT-23-5", 5), ("TO-220-3", 3), ("TO-252-2", 2), ("TSOT-23-6_MK06A", 6),
                    ("QFN-24-1EP_4x4mm_P0.5mm", 24), ("HTSSOP-20-1EP_4.4x6.5mm_P0.65mm", 20), ("LQFP-48", 48),
                    ("DFN-8-1EP_2x3mm_P0.5mm", 8), ("BGA-256", 256), ("MSOP-10", 10), ("DFN1006-2", 2)):
        assert D.name_facts(name)["count"] == n, name
    for name in ("SOT-23", "SOD-123", "SOT-23-⑤"):
        assert D.name_facts(name)["count"] is None, name


def test_the_self_check_no_longer_says_the_module_has_one_pin():
    spec = {"name": "ESP32-S3-MINI-1", "package_type": "custom", "pin_count": 65}
    review = []
    D.self_check(spec, {"pins": []}, review)
    assert not any("says 1 pins" in m for m in review), review
    spec = {"name": "SOIC-8", "package_type": "gullwing", "pin_count": 14}
    review = []
    D.self_check(spec, {"pins": []}, review)
    assert any("name SOIC-8 says 8 pins, pin_count is 14" in m for m in review), review
