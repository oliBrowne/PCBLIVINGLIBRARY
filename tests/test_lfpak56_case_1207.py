"""Nexperia's outline code SOT-669 is one land, KiCad's LFPAK56 (the table's entry is drawn from it): a part search's
case 'SC-100, SOT-669' names it. The family word LFPAK stays several lands (LFPAK33, LFPAK56D, LFPAK56E, LFPAK88), so a
device package that names another body beside that case, or no body of the table, keeps the part with the other
sources (BUK9Y4R4-40E,115 2026-12-07: case 'SC-100, SOT-669', device package 'LFPAK56, Power-SO8')."""
from ecadlib import librarian as L
from ecadlib import stdparts as SP

CASE = "SC-100, SOT-669"
DESC = "MOSFET N-CH 40V 100A LFPAK56"


def _standard(case, device, desc=DESC, kind="Q"):
    r = L.resolve_standard([desc], case, device, kind, "X", desc)
    return r["footprint"], str(r.get("fp_how") or "")


def test_the_outline_code_sot669_names_kicads_lfpak56():
    assert SP.footprint_for(["SOT-669"])[0] == "LFPAK56" and SP.footprint_for(["SOT669"])[0] == "LFPAK56"
    assert L.case_land(CASE, "Q") == "LFPAK56" and L.case_land(CASE) == "LFPAK56"
    for device in ("LFPAK56, Power-SO8", "Power-SO8, LFPAK56", "LFPAK56", "LFPAK-56", "SOT-669", "", None):
        assert L.case_or_device_land(CASE, device, "Q") == "LFPAK56", device
    name, how = _standard(CASE, "LFPAK56, Power-SO8")
    assert name == "LFPAK56" and "SC-100, SOT-669" in how and "LFPAK56, Power-SO8" in how
    assert _standard(CASE, "")[0] == "LFPAK56"


def test_the_lfpak56_land_has_four_leads_and_the_mounting_base_as_pad_5():
    from ecadlib import footprint_bench as B
    pads = B.numbers(SP.build("LFPAK56")[0])["pads"]
    assert sorted({str(p[0]) for p in pads if str(p[0])}) == ["1", "2", "3", "4", "5"]
    assert SP.packages()["LFPAK56"]["pin_count"] == 5


def test_another_body_as_the_device_package_names_no_land():
    for device in ("LFPAK56E", "LFPAK56D", "LFPAK33", "LFPAK88", "LFPAK", "LFPAK4", "4-LFPAK", "5-LFPAK56",
                   "LFPAK56E, Power-SO8", "PowerPAK SO-8", "Power-SO8", "8-SO", "8-SOIC", "D2PAK", "SOT-223"):
        assert L.case_or_device_land(CASE, device, "Q") is None, device
        assert _standard(CASE, device)[0] is None, device


def test_the_family_word_and_other_outline_codes_still_name_no_land():
    for case in ("LFPAK", "LFPAK56, Power-SO8", "SOT-1023, 4-LFPAK", "SOT-1205", "SOT-1205, 8-LFPAK56",
                 "SOT-1210, 8-LFPAK33", "SC-100", "8-SOT-669", "SOT-669, SOT-223", "SOT-669, SOT-23", "SOT-66", "SOT-6690"):
        assert L.case_land(case, "Q") is None, case
        assert L.case_or_device_land(case, "", "Q") is None, case
    assert L.case_or_device_land("", "LFPAK56, Power-SO8", "Q") is None            # the device package alone: the family's words
    assert _standard("", "LFPAK56, Power-SO8")[0] is None
    assert SP.footprint_for(["MOSFET N-CH 40V 100A LFPAK"])[0] is None and SP.footprint_for(["LFPAK56E"])[0] is None


def test_a_power_package_word_as_the_device_package_keeps_the_plain_case_land_unbuilt():
    soic = '8-SOIC (0.154", 3.90mm Width)'
    for device in ("PowerSO-8", "PowerPAK SO-8", "SO-8FL", "LFPAK56"):
        assert L.case_or_device_land(soic, device, "U") is None, device
    for device in ("8-SOIC", "8-SO", "", None):                                     # as before
        assert L.case_or_device_land(soic, device, "U") == "SOIC-8_3.9x4.9mm_P1.27mm", device


def test_a_powerdi_123_diode_is_named_as_before():
    for device in ("PowerDI™ 123", "PowerDI123", "POWERDI®123", "", None):
        assert L.case_or_device_land("PowerDI™ 123", device, "D") == "D_PowerDI-123", device
    assert L.case_or_device_land("PowerDI™ 123", "SOD-123F", "D") is None
