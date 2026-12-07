"""A part search's case that counts its leads beside the tab ('TO-263-6, D2PAK (5 Leads + Tab), TO-263BA') names the
land with that many leads: the family word D2PAK in it is KiCad's two-lead TO-263-2, which case_land answered for the
five- and seven-lead D2PAK too (LM2575D2T-5R4G, found 2026-12-07; the standard step refused it later, the case
comparisons that ask case_land did not)."""
from ecadlib import librarian as L
from ecadlib import stdparts as SP


def test_a_two_lead_dpak_or_d2pak_case_names_its_land_as_before():
    assert L.case_land("TO-263-3, D2PAK (2 Leads + Tab), TO-263AB", "U") == "TO-263-2"
    assert L.case_land("TO-252-3, DPAK (2 Leads + Tab), SC-63", "Q") == "TO-252-2"
    assert L.case_or_device_land("TO-252-3, DPAK (2 Leads + Tab), SC-63", "TO-252-3", "Q") == "TO-252-2"
    assert L.case_land("D2PAK", "U") == "TO-263-2"
    assert SP.leads_tab_clash("TO-263-3, D2PAK (2 Leads + Tab), TO-263AB", "TO-263-2") is None
    assert SP.leads_tab_clash("SOT-223", "SOT-223-3_TabPin2") is None and SP.leads_tab_clash("", "TO-263-2") is None
    assert SP.leads_tab_clash("8-SOIC (2 Leads + Tab)", "SOIC-8_3.9x4.9mm_P1.27mm") is None      # no tab land: not judged


def test_a_case_with_another_lead_count_does_not_name_the_two_lead_land():
    for case, n in (("TO-263-6, D2PAK (5 Leads + Tab), TO-263BA", 5), ("TO-263-8, D2PAK (7 Leads + Tab), TO-263CA", 7),
                    ("TO-263-4, D2PAK (3 Leads + Tab), TO-263AA", 3), ("D2PAK (5 Leads + Tab)", 5),
                    ("TO-252-4, DPAK (3 Leads + Tab)", 3), ("DPAK (4 leads+tab)", 4)):
        assert L.case_land(case, "U") is None and L.case_land(case, "Q") is None, case
        for device in ("D2PAK-5", "D2PAK", "DPAK", ""):
            assert L.case_or_device_land(case, device, "U") is None, (case, device)
    assert SP.leads_tab_clash("TO-263-6, D2PAK (5 Leads + Tab), TO-263BA", "TO-263-2") == 5
    assert SP.leads_tab_clash("D2PAK (1 Lead + Tab)", "TO-263-2") == 1
