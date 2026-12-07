"""A distributor's wide SOIC (DigiKey '16-SOIC (0.295", 7.50mm Width)') names KiCad's SOIC-nW land by its width, though
the text has no 'W' (2026-12-06 hold audit: DS3231SN#, MAX7219CWG+ got "no standard package with those dimensions").
The width picks the land only when what is left is one land: lands of one width and count with other pads (SOIC-20W
12.8 vs 15.4 mm, SOIC-8 5.3x5.3 vs 5.3x6.2) stay unresolved. Plain functions: python3 -m tests.run_all test_soic_wide_case"""
from ecadlib import stdparts as S


def P(text):
    return S.ic_package(text)[0]


def test_a_wide_soic_by_its_width_in_words_is_the_w_land():
    assert P('16-SOIC (0.295", 7.50mm Width)') == "SOIC-16W_7.5x10.3mm_P1.27mm"    # 10.3 / 12.8 mm long: same pads
    assert P('24-SOIC (0.295", 7.50mm Width)') == "SOIC-24W_7.5x15.4mm_P1.27mm"
    assert P('18-SOIC (0.295", 7.50mm Width)') == "SOIC-18W_7.5x11.6mm_P1.27mm"
    assert P("SOIC-16 300mil") == "SOIC-16W_7.5x10.3mm_P1.27mm"
    assert S.footprint_for(["", '24-SOIC (0.295", 7.50mm Width)'], "U", "X")[0] == "SOIC-24W_7.5x15.4mm_P1.27mm"


def test_a_wide_soic_named_without_w_in_kicad_still_fits():
    assert P('32-SOIC (0.295", 7.50mm Width)') == "SOIC-32_7.518x20.777mm_P1.27mm"


def test_wide_lands_with_other_pads_stay_unresolved():
    for n in (20, 28):                                # SOIC-20W 12.8 / 15.4, SOIC-28W 17.9 / 18.7: other pads
        name, why = S.ic_package(f'{n}-SOIC (0.295", 7.50mm Width)')
        assert name is None and "ambiguous" in why, why
    assert P('14-SOIC (0.295", 7.50mm Width)') is None          # SOIC-14W: not in the checked table


def test_narrow_and_208_mil_soic_are_unchanged():
    assert P('8-SOIC (0.154", 3.90mm Width)') == "SOIC-8_3.9x4.9mm_P1.27mm"
    assert P('16-SOIC (0.154", 3.90mm Width)') == "SOIC-16_3.9x9.9mm_P1.27mm"
    name, why = S.ic_package('8-SOIC (0.209", 5.30mm Width)')   # 5.3x5.3 and 5.3x6.2 have other pads
    assert name is None and "ambiguous" in why, why
    assert P('16-SOIC (0.209", 5.30mm Width)') is None          # not the SOIC-16W_5.3x10.2 land by a 'W' it lacks


def test_a_width_the_table_has_no_land_for_stays_unresolved():
    for t in ('16-SOIC (0.276", 7.00mm Width)', '16-SOIC (0.346", 8.80mm Width)', '8-SOIC (0.295", 7.50mm Width)',
              '20-SOIC (0.433", 11.00mm Width) Exposed Pad', '16-SOIC (0.295", 7.50mm Width) Exposed Pad',
              '16-SOIC (0.295", 7.50mm Width), 14 Leads'):
        assert P(t) is None, t
