"""KiCad's own land missed by name matching (2026-12-06, diagnosis E3 P2/P3a, E5 pattern 3):
(A) KiCad zero-pads a pin-count field (Hirose_DF13-02P-1.25DSA for DF13-2P-1.25DSA); (B) a bare size token ('3.5mm')
was read as the part number of Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal; (C) a short all-digit MPN named after its maker
(BatteryHolder_Keystone_1042_1x18650 for Keystone 1042).
Plain functions: python3 -m tests.run_all test_kicad_name_match_1206"""
from ecadlib import librarian as L

DF13 = [f"Hirose_DF13-{n:02d}P-1.25{s}_1x{n:02d}_P1.25mm_{o}" for n in (2, 3, 12, 15)
        for s, o in (("DSA", "Vertical"), ("DS", "Horizontal"))]
OTHER = ["JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "Molex_PicoBlade_53261-0471_1x04-1MP_P1.25mm_Horizontal",
         "USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal"]
AUDIO = ["Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal", "Jack_3.5mm_CUI_SJ-3524-SMT_Horizontal",
         "Jack_6.35mm_Neutrik_NMJ6HCD2_Horizontal"]
BATT = ["BatteryHolder_Keystone_1042_1x18650", "BatteryHolder_Keystone_104_1x23mm", "BatteryHolder_Keystone_500",
        "BatteryHolder_Keystone_3034_1x20mm", "Jack_3.5mm_Lumberg_1503_02_Horizontal",
        "Jack_3.5mm_Lumberg_1503_03_Horizontal", "GDT_Bourns_2038", "BatteryHolder_MPD_BC2003_1x2032"]


def _lib():
    k = L.KiCadLibrary.__new__(L.KiCadLibrary)
    k.footprints = {n: ["Connector_Hirose"] for n in DF13}
    k.footprints.update({n: ["Connector_Other"] for n in OTHER})
    k.footprints.update({n: ["Connector_Audio"] for n in AUDIO})
    k.footprints.update({n: ["Battery"] for n in BATT})
    k.symbols = {}
    k._build_norm()
    return k


H = "Connector_Hirose:Hirose_DF13-02P-1.25"


def test_a_zero_padded_pin_count_is_the_same_part_number():
    k = _lib()
    assert k.footprint_by_mpn("DF13-2P-1.25DSA") == H + "DSA_1x02_P1.25mm_Vertical"
    assert k.footprint_by_series("DF13-2P-1.25DSA") == H + "DSA_1x02_P1.25mm_Vertical"
    assert k.footprint_by_series("DF13-2P-1.25DSA(50)") == H + "DSA_1x02_P1.25mm_Vertical"
    assert k.footprint_by_mpn("DF13-2P-1.25DS") == H + "DS_1x02_P1.25mm_Horizontal"
    assert k.footprint_by_series("DF13-2P-1.25DS") == H + "DS_1x02_P1.25mm_Horizontal"
    assert L.land_named_after(H + "DSA_1x02_P1.25mm_Vertical", "DF13-2P-1.25DSA", None)
    assert L.land_named_after(H + "DSA_1x02_P1.25mm_Vertical", "DF13-02P-1.25DSA", None)    # as before
    assert L.unpad("DF13-02P-1.25DSA") == "DF13-2P-1.25DSA"


def test_only_leading_zeros_of_a_pin_count_differ_never_its_digits_or_the_rest():
    k = _lib()
    for m in ("DF13-12P-1.25DSA", "DF13-20P-1.25DSA", "DF13-21P-1.25DSA", "DF13-4P-1.25DSA"):
        got = (k.footprint_by_mpn(m), k.footprint_by_series(m))
        assert all(g is None or "_DF13-12P" in g and m.startswith("DF13-12P") for g in got), (m, got)
    assert k.footprint_by_mpn("DF13-2P-1.25DSB") is None and k.footprint_by_series("DF13-2P-1.25DSB") is None
    assert not L.land_named_after(H + "DSA_1x02_P1.25mm_Vertical", "DF13-2P-1.25DS", None)     # DSA is not DS
    assert not L.land_named_after(H + "DS_1x02_P1.25mm_Horizontal", "DF13-2P-1.25DSA", None)
    assert not L.land_named_after("Connector_Hirose:Hirose_DF13-12P-1.25DSA_1x12_P1.25mm_Vertical",
                                  "DF13-2P-1.25DSA", None)
    assert not L.land_named_after(H + "DSA_1x02_P1.25mm_Vertical", "DF13-2P-1.25DSA-TR", None)  # an ordering code
    assert L.unpad("DF13-20P") == "DF13-20P" and L.unpad("53261-0471") == "53261-0471"           # no letter after
    assert L.unpad("USB4105-0xx") == "USB4105-0xx"                    # a KiCad wildcard 'xx' is not the letter


def test_a_bare_size_token_is_never_the_part_number():
    assert not L._pn_token("3.5mm") and not L._pn_token("6.35mm") and not L._pn_token("10.5mm")
    assert L._pn_token("SJ-3523-SMT") and L._pn_token("NMJ6HCD2")
    k = _lib()
    assert k.footprint_by_series("SJ-3523-SMT-TR") == "Connector_Audio:Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal"
    assert k.footprint_by_series("SJ-3523-SMT") == "Connector_Audio:Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal"
    assert L.land_named_after("Connector_Audio:Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal", "SJ-3523-SMT", None)
    # with its tape-and-reel code it is a series pick: compared with the datasheet's land before it is released
    assert not L.land_named_after("Connector_Audio:Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal", "SJ-3523-SMT-TR", None)
    for m in ("SJ-3525-SMT-TR", "SJ-3523-SMTX", "SJ-35-SMT-TR", "3.5MM-JACK"):
        assert k.footprint_by_series(m) is None, m


def test_a_short_number_after_its_makers_name_is_that_makers_land_to_compare():
    k = _lib()
    F = k.footprint_by_maker_number
    assert F("1042", ["Keystone"]) == "Battery:BatteryHolder_Keystone_1042_1x18650"
    assert F("1042", ["Keystone Electronics", "Keystone"]) == "Battery:BatteryHolder_Keystone_1042_1x18650"
    # a land named after the maker and number is still compared with the datasheet (not 'no look needed')
    assert not L.land_named_after("Battery:BatteryHolder_Keystone_1042_1x18650", "1042", None)


def test_a_short_number_needs_its_maker_and_the_whole_number():
    k = _lib()
    F = k.footprint_by_maker_number
    assert F("1042", []) is None and F("1042", [None, ""]) is None          # no maker named: no pick by number
    assert F("1042", ["Bourns"]) is None                                    # another maker's number
    assert F("1042", ["Keystone", "Bourns"]) is None                        # the BOM and the search disagree
    assert F("2038", ["Keystone"]) is None                                  # Bourns' land, Keystone's number
    assert F("042", ["Keystone"]) is None and F("10420", ["Keystone"]) is None   # inside or around a number
    assert F("104", ["Keystone"]) == "Battery:BatteryHolder_Keystone_104_1x23mm"   # not 1042's
    assert F("1503", ["Lumberg"]) is None                                   # '1503 02': the number goes on
    assert F("1042P", ["Keystone"]) is None and F("1042-1", ["Keystone"]) is None   # not all digits
    assert F("2003", ["MPD"]) is None                                       # BC2003: the number inside a token
