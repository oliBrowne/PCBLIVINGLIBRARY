"""Leftovers of the second reviews of 2026-12-09 (streams stdtable, pagepick, smalls), each small: a check that was
looser or slower than it meant to be. The texts and lands are SYNTHETIC unless a test says otherwise.
Plain functions, no pytest needed: python3 -m tests.run_all test_minors_1209"""
from ecadlib import datasheet as D, stdparts as SP


def _read_of(name, w=None, h=None, sx=1.0, sy=1.0):
    """A read of the table land `name` as built (its own frame), every pad w x h where given, the pads spread by sx/sy."""
    pads = []
    for p in SP.build(name)[1]["pads"]:
        pads.append({"num": str(p["num"]), "x": p["x"] * sx, "y": p["y"] * sy,
                     "w": p["w"] if w is None else w, "h": p["h"] if h is None else h})
    return {"pads": pads}


# stdtable review 2 item 1: a pad of a through-hole land drawn from pad 1 could grow without limit away from its
# nearest neighbour. Only a DIP's two rows have room for a longer pad (a maker's oblong pad across the rows), and
# only up to twice the land's pad; a TO-220, TO-92, TO-247 or axial diode is compared in both sides as on main
def test_a_through_hole_pad_grown_away_from_its_neighbour_is_held_unless_a_dip_pad_up_to_twice_as_long():
    for name, kw in (("TO-220-3_Vertical", dict(h=6.0)), ("TO-220-3_Vertical", dict(h=3.0)),
                     ("TO-92_Inline", dict(h=3.0)), ("TO-92_Inline", dict(h=2.4)),
                     ("TO-247-3_Vertical", dict(h=9.0)), ("D_DO-41_SOD81_P10.16mm_Horizontal", dict(h=5.0)),
                     ("D_DO-35_SOD27_P7.62mm_Horizontal", dict(h=3.0)),
                     ("DIP-8_W7.62mm", dict(w=7.0)), ("DIP-8_W7.62mm", dict(w=4.0)), ("DIP-8_W7.62mm", dict(w=3.3)),
                     ("DIP-40_W15.24mm", dict(w=5.0)), ("DIP-4_W7.62mm", dict(w=3.5))):
        got = D.std_pads({"name": name}, _read_of(name, **kw))
        assert got and "the package's is" in got[1], (name, kw, got)
    # what the rule was made for: a maker's oblong DIP pads across the rows, up to twice the 1.6 mm pad
    for name in ("DIP-4_W7.62mm", "DIP-8_W7.62mm", "DIP-24_W10.16mm", "DIP-40_W15.24mm"):
        for w in (2.4, 2.6, 3.0, 3.2):
            assert D.std_pads({"name": name}, _read_of(name, w=w)) is None, (name, w)
        assert D.std_pads({"name": name}, _read_of(name, w=1.74, h=1.8)) is None, name    # AQY212EH's read
    # within the usual tolerance any land passes either way, as before
    for name, kw in (("TO-220-3_Vertical", dict(h=2.6)), ("TO-92_Inline", dict(h=2.0)),
                     ("D_DO-41_SOD81_P10.16mm_Horizontal", dict(h=2.8))):
        assert D.std_pads({"name": name}, _read_of(name, **kw)) is None, (name, kw)
    # toward the neighbour, or shrunk, a DIP pad is held as before
    for kw in (dict(h=2.4), dict(w=0.8), dict(w=2.5, h=2.4)):
        assert D.std_pads({"name": "DIP-8_W7.62mm"}, _read_of("DIP-8_W7.62mm", **kw)), kw


# stdtable review 2 item 2: a part search's case and device package that name two packages gave one of their lands:
# the case's when the device package names no table land ('8-TSSOP (0.173", 4.40mm Width)' + '8-HTSSOP': no exposed
# pad), the device package's when the case names none ('TO-263-4, D2PAK (3 Leads + Tab)' + 'SOT-89-3'). They now
# name no land (held), and every pair of the replay's DigiKey data that names a land still names it
REAL_PAIRS = (    # (case, device package, kind, land): DigiKey's own texts of the 998-part replay
    ('8-TSSOP (0.173", 4.40mm Width)', '8-TSSOP', 'U', 'TSSOP-8_4.4x3mm_P0.65mm'),
    ('8-SOIC (0.154", 3.90mm Width)', '8-SOP', 'U', 'SOIC-8_3.9x4.9mm_P1.27mm'),
    ('14-SOIC (0.154", 3.90mm Width)', '14-SOP', 'U', 'SOIC-14_3.9x8.7mm_P1.27mm'),
    ('100-LQFP', '100-TQFP (14x14)', 'U', 'TQFP-100_14x14mm_P0.5mm'),
    ('44-LQFP', '44-TQFP (10x10)', 'U', 'TQFP-44_10x10mm_P0.8mm'),
    ('8-TSSOP, 8-MSOP (0.118", 3.00mm Width)', '8-MSOP', 'U', 'MSOP-8_3x3mm_P0.65mm'),
    ('3-SMD, SOT-23-3 Variant', 'SOT-23-3', 'Q', 'SOT-23'),
    ('SC-70, SOT-323', 'SC-70-3 (SOT323)', 'Q', 'SOT-323_SC-70'),
    ('TO-263-3, D2PAK (2 Leads + Tab), TO-263AB', 'D2PAK', 'Q', 'TO-263-2'),
    ('TO-236-3, SC-59, SOT-23-3', 'TO-236AB', 'Q', 'SOT-23'),
    ('TO-236-3, SC-59, SOT-23-3', 'SOT-23-3 (TO-236)', 'Q', 'SOT-23'),
    ('TO-236-3, SC-59, SOT-23-3', 'Micro3™/SOT-23', 'Q', 'SOT-23'),
    ('DO-214AA, SMB', 'DO-214AA (SMBJ)', 'D', 'D_SMB'),
    ('SOT-553', 'SOT-5', 'U', 'SOT-553'),
    ('SC-74A, SOT-753', 'SOT-25', 'U', 'SOT-23-5'),
    ('6-TSSOP, SC-88, SOT-363', 'SC-88/SC70-6/SOT-363', 'U', 'SOT-363_SC-70-6'),
    ('6-TSSOP, SC-88, SOT-363', '6-TSSOP', 'U', 'SOT-363_SC-70-6'),
    ('5-TSSOP, SC-70-5, SOT-353', '5-TSSOP', 'U', 'SOT-353_SC-70-5'),
    ('SC-79, SOD-523', 'PG-SC79-2-1', 'D', 'D_SOD-523'),
    ('SC-100, SOT-669', 'LFPAK56, Power-SO8', 'Q', 'LFPAK56'),
    ('16-DIP (0.300", 7.62mm)', '16-PDIP', 'U', 'DIP-16_W7.62mm'),
    ('28-DIP (0.300", 7.62mm)', '28-SPDIP', 'U', 'DIP-28_W7.62mm'),
    ('SOT-23-5 Thin, TSOT-23-5', 'TSOT-23-5', 'U', 'TSOT-23-5'),
    ('SOT-23-5 Thin, TSOT-23-5', '5-TSOP', 'U', 'SOT-23-5'),
    ('SOT-23-5 Thin, TSOT-23-5', 'SOT-23-THIN', 'U', 'SOT-23-5'),
    ('DO-204AL, DO-41, Axial', 'DO-204AL (DO-41)', 'D', 'D_DO-41_SOD81_P10.16mm_Horizontal'),
    ('TO-220-3', 'TO-220AB', 'Q', 'TO-220-3_Vertical'),
    ('TO-226-3, TO-92-3 (TO-226AA)', 'TO-92-3', 'Q', 'TO-92_Inline'),
    ('SOD-882', 'DFN1006-2', 'D', 'D_SOD-882'),
    ('44-TSOP (0.400", 10.16mm Width)', '44-TSOP II', 'U', 'TSOP-II-44_10.16x18.41mm_P0.8mm'),
    ('0402 (1006 Metric)', '1006 (0402)', 'D', 'D_0402_1005Metric'),
    ('32-TQFP', '32-TQFP (7x7)', 'U', 'TQFP-32_7x7mm_P0.8mm'),
    ('POWERDI®123', 'PowerDI™ 123', 'D', 'D_PowerDI-123'),
    ('SOT-23-8 Thin, TSOT-23-8', 'TSOT-23-8', 'U', 'TSOT-23-8'))


def test_a_case_and_device_package_naming_two_packages_name_no_land():
    from ecadlib import librarian as L
    tssop = '8-TSSOP (0.173", 4.40mm Width)'
    for dev in ('8-HTSSOP', '8-TSSOP-EP', 'PowerPAD-8', '8-HVSSOP', '8-TSSOP PowerPAD', '8-TSSOP Exposed Pad',
                '14-HTSSOP', '14-TSSOP', '8-SOIC', '8-SO', '8-QFN (3x3)', '8-PowerTSSOP'):
        assert L.case_or_device_land(tssop, dev, "U") is None, dev
    for case, dev in (('8-SOIC (0.154", 3.90mm Width)', '8-SOIC-EP'), ('8-SOIC (0.154", 3.90mm Width)', '8-HSOIC'),
                      ('8-SOIC (0.154", 3.90mm Width)', '8-SO PowerPAD'), ('8-SOIC (0.154", 3.90mm Width)', '8-TSSOP'),
                      ('8-SOIC (0.154", 3.90mm Width)', '14-SOIC'), ('14-TSSOP (0.173", 4.40mm Width)', '14-HTSSOP'),
                      ('SOT-89-3', 'SOT-223'), ('SOT-89-3', 'D2PAK'), ('SOT-89-3', 'TO-263-3'), ('SOT-89-3', 'DPAK'),
                      # the case names none, the device package one: the case's own package words say another
                      ("TO-263-4, D2PAK (3 Leads + Tab)", "SOT-89-3"), ("TO-263-4, D²Pak (3 Leads + Tab), TO-263AA", "SOT-89"),
                      ("TO-252-4, DPak (3 Leads + Tab)", "SOT-89-3"), ("TO-252-5, DPak (4 Leads + Tab)", "TO-263-4"),
                      ("TO-261-4, TO-261AA", "SOT-89-3"), ("SOT-223-4 (3 Leads + Tab)", "SOT-89-3"),
                      ("D2PAK (3 Leads + Tab)", "SOT-89-3")):
        for kind in ("U", "Q", None):
            assert L.case_or_device_land(case, dev, kind) is None, (case, dev, kind)
    for case, dev, kind, land in REAL_PAIRS:
        assert L.case_or_device_land(case, dev, kind) == land, (case, dev, kind)
    # a device package that says nothing more, or no device package: the case's land as before
    assert L.case_or_device_land(tssop, "", "U") == "TSSOP-8_4.4x3mm_P0.65mm"
    assert L.case_or_device_land(tssop, "8-TSSOP (4.4x3)", "U") == "TSSOP-8_4.4x3mm_P0.65mm"


# found while closing item 2 (2026-12-09, the replay's own DigiKey data): BD139's device package 'SOT-32-3' (NXP's
# SOT32 outline, TO-126, with 3 leads) was read as SOT-323, so its case 'TO-225AA, TO-126-3' and that device package
# named the SC-70 land. A lead count written after an outline number is never glued onto it to make another outline
def test_an_outline_number_and_its_lead_count_are_never_read_as_another_outline():
    from ecadlib import librarian as L
    for t in ("SOT-32-3", "SOT-2-3", "SOT-8-9", "SOT-36-3", "SOT-35-3", "SOT 32 3"):
        assert SP.named_package(t, strict=True)[0] is None, t
        assert SP.footprint_for([t], "Q")[0] is None, t
        assert L.case_land(t, "Q") is None, t
    assert L.case_or_device_land("TO-225AA, TO-126-3", "SOT-32-3", "Q") is None
    # the outline with its own lead count is read as before
    for t, land in (("SOT-23-5", "SOT-23-5"), ("SOT23-5", "SOT-23-5"), ("SC-70-6", "SOT-363_SC-70-6"),
                    ("SC-70-3", "SOT-323_SC-70"), ("SC-70-5", "SOT-353_SC-70-5"), ("TO-92-3", "TO-92_Inline"),
                    ("SOT-89-3", "SOT-89-3"), ("SOT-23-6", "SOT-23-6"), ("SOT-323", "SOT-323_SC-70"),
                    ("TO-220-3", "TO-220-3_Vertical"), ("SOT-363", "SOT-363_SC-70-6"), ("SOT-23", "SOT-23")):
        assert SP.named_package(t, strict=True)[0] == land, t


# stdtable review 2026-12-09 (F5): a lead count written before the package name could be one fewer than the land's on a
# land with a tab or an exposed pad, so the two-lead TO-252-2 took '4-DPAK' (three leads and a tab: no pad for the
# middle lead) and SOT-89-3 '2-SOT-89'. The count may be the leads, or one more where a tab or pad is counted
def test_a_lead_count_before_the_name_is_the_land_s_leads_or_one_more_for_its_tab_never_fewer():
    from ecadlib import librarian as L
    for t in ("4-DPAK", "4-TO-252", "4-D2PAK", "2-SOT-89", "6-SOT-669", "4-SOT-883"):
        for kind in ("U", "Q", None):
            assert L.case_land(t, kind) is None, (t, kind)
    for t, land in (("2-DPAK", "TO-252-2"), ("3-DPAK", "TO-252-2"), ("3-D2PAK", "TO-263-2"), ("3-SOT-89", "SOT-89-3"),
                    ("4-SOT-89", "SOT-89-3"), ("4-SOT-669", "LFPAK56"), ("5-SOT-669", "LFPAK56"), ("3-SOT-883", "SOT-883"),
                    ("3-SOT-23", "SOT-23")):
        assert L.case_land(t, "Q") == land, t
    assert SP.count_first_clash("4-DPAK", "TO-252-2") == 4 and SP.count_first_clash("3-DPAK", "TO-252-2") is None
    assert SP.count_first_clash("2-SOT-89", "SOT-89-3") == 2 and SP.count_first_clash("4-SOT-89", "SOT-89-3") is None
    dfn = "DFN-8-1EP_3x3mm_P0.5mm_EP1.65x2.38mm"
    assert SP._counts_ok(dfn) == {8, 9} and SP.count_first_clash("7-DFN", dfn) == 7
    assert SP.count_first_clash("9-DFN Exposed Pad", dfn) is None and SP.count_first_clash("8-DFN", dfn) is None
    assert SP._counts_ok("TO-252-2") == {2, 3} and SP._counts_ok("SOT-223") == {3, 4} and SP._counts_ok("SOT-23") == {3}
    assert SP._counts_ok("no such land") == set()
    # the device package beside a case (names_other_package): the same counts
    assert L.names_other_package("4-DPAK", "TO-252-2") == "4-DPAK" and L.names_other_package("3-DPAK", "TO-252-2") is None
