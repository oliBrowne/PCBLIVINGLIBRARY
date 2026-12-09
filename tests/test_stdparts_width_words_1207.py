"""A distributor's width in words is the body ACROSS the leads, and on a short package that is the LONGER side
(run 2026-12-06: TPS2113APWR, '8-TSSOP (0.173", 4.40mm Width)', is JEDEC MO-153 AA, 4.4 x 3.0 mm, KiCad's
TSSOP-8_4.4x3mm_P0.65mm; the table compared the width with the shorter side only and answered 'no standard package with
those dimensions', so the part had no footprint source beside the datasheet read). The second pass is tried only for
the bodies JEDEC registers by their width (the 4.4 mm TSSOP, the 5.3 mm SSOP), only when no package of that family and
pin count has the width as its shorter side, and takes every pitch KiCad has.
python3 -m tests.run_all test_stdparts_width_words_1207"""
import re

from ecadlib import stdparts as SP

LONG_SIDE = {'8-TSSOP (0.173", 4.40mm Width)': "TSSOP-8_4.4x3mm_P0.65mm",       # JEDEC MO-153 AA
             '8-SSOP (0.209", 5.30mm Width)': "SSOP-8_5.3x3mm_P0.65mm"}         # JEDEC MO-150 AA


def test_a_width_in_words_may_be_the_longer_side():
    for text, name in LONG_SIDE.items():
        assert SP.footprint_for([text])[0] == name, text
    r = SP.resolve(['8-TSSOP (0.173", 4.40mm Width)'], "U", "TPS2113APWR")
    assert r["footprint"] == "TSSOP-8_4.4x3mm_P0.65mm", r


def test_a_width_that_is_the_shorter_side_answers_as_before():
    # KiCad also has TSSOP-14_4.4x3.6mm_P0.4mm (JEDEC MO-194): its first size is 4.4 too, and it must not make the
    # everyday 14-TSSOP ambiguous
    for text, name in (('14-TSSOP (0.173", 4.40mm Width)', "TSSOP-14_4.4x5mm_P0.65mm"),
                       ('16-TSSOP (0.173", 4.40mm Width)', "TSSOP-16_4.4x5mm_P0.65mm"),
                       ('8-SOIC (0.154", 3.90mm Width)', "SOIC-8_3.9x4.9mm_P1.27mm"),
                       ('16-SOIC (0.295", 7.50mm Width)', "SOIC-16W_7.5x10.3mm_P1.27mm")):
        assert SP.footprint_for([text])[0] == name, text


def test_a_makers_own_short_wide_body_stays_unresolved():
    # KiCad's only 7.5 mm SOIC-8 is drawn from TI's DWV (11.5 mm between the lead tips); other makers' 7.5 mm SOIC-8
    # bodies are 10.0 to 10.3 mm across the tips. One width, two lands: not this rule's to pick
    for text in ('8-SOIC (0.295", 7.50mm Width)', '8-SO (0.295", 7.50mm Width)', '8-SOP (0.295", 7.50mm Width)'):
        assert SP.footprint_for([text])[0] is None, text
    assert "SOIC-8_7.5x5.85mm_P1.27mm" in SP.packages()          # (by its full name it is still there)


def test_two_leads_a_side_stay_unresolved():
    # a four-lead SO body is sold at 1.27 mm (TLP291: 4.55 x 2.6) and at 2.54 mm pitch (4.55 x 3.7, 4.4 x 3.6) under
    # one width: the name does not fix the land, whatever KiCad happens to have
    for text in ('4-SOIC (0.179", 4.55mm Width)', '4-SOP (0.173", 4.40mm Width)', '4-SOP (0.295", 7.50mm Width)',
                 '4-SSOP (0.173", 4.40mm Width)', '4-SO (0.179", 4.55mm Width)'):
        name, why = SP.footprint_for([text])
        assert name is None, (text, name)


def test_the_wrong_side_and_unchecked_lands_stay_out():
    # 3.00 mm is not the width of SSOP-8_5.3x3mm (it is 5.3 mm across the leads), and KiCad's 2.95 mm SSOP-8 is not
    # in the checked table
    for text in ('8-SSOP (0.118", 3.00mm Width)', '8-SSOP (0.116", 2.95mm Width)', '8-VSSOP (0.091", 2.30mm Width)',
                 '8-TSSOP (0.118", 3.00mm Width)', '8-MSOP (0.173", 4.40mm Width)'):
        assert SP.footprint_for([text])[0] is None, text
    # two bodies of one width (5.3 x 5.3 and 5.3 x 6.2 mm): still the owner's decision, not this rule's
    name, why = SP.footprint_for(['8-SOIC (0.209", 5.30mm Width)'])
    assert name is None and "ambiguous" in why, (name, why)
    # a lead removed, an exposed pad without its size, a power package
    for text in ('8-TSSOP (0.173", 4.40mm Width), 7 Leads', '8-HTSSOP (0.173", 4.40mm Width)',
                 '8-TSSOP (0.173", 4.40mm Width) Exposed Pad', '8-PowerTSSOP (0.173", 4.40mm Width)'):
        assert SP.footprint_for([text])[0] is None, text


def test_the_second_pass_resolves_these_texts_and_no_others():
    """Every 'N-FAM (W mm Width)' text KiCad's generic names can form: the ones answered with a package whose SHORTER
    side is not that width are exactly the two above (a new KiCad name that widens this must be looked at)."""
    got, seen = {}, set()
    for g, n in SP._generic():
        m = re.search(r"_(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)mm", n)
        for w in (float(m.group(1)), float(m.group(2))) if m else ():
            if (g["fam"], g["pins"], w) in seen:
                continue
            seen.add((g["fam"], g["pins"], w))
            text = f'{g["pins"]}-{g["fam"]} ({w / 25.4:.3f}", {w:.2f}mm Width)'
            name = SP.footprint_for([text])[0]
            if not name:
                continue
            body = re.search(r"_(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)mm", name)
            if body and abs(min(float(body.group(1)), float(body.group(2))) - w) > 0.051:
                got[text] = name
    assert got == LONG_SIDE, got
