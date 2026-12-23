"""Lands a distributor names plainly that the checked table did not hold (run 2026-12-06, 287 held parts surveyed):
the plain DIP (MAX232ECPE+, MAX7219CNG+, AQY212EH), SOT-553 (TPD2E001DRLR), TSOT-23-8 / SOT-23-8 (MP2143DJ-LF-Z) and
the 44-lead 400 mil TSOP-II (IS62WV51216EBLL-45TLI). Each is a pad table of KiCad's own land (pads, numbers, holes),
compared with kicad-footprints like every other entry (tests/test_stdparts.py, fixture stdparts_kicad_numbers).
What the name does not fix stays out: SOT-563 / SOT-666, SOT-723, DIP-32_W7.62mm, long-pad and socket DIP lands.
python3 -m tests.run_all test_stdparts_new_lands_1207"""
from ecadlib import stdparts as SP

DIP = {"7.62": (4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 28), "10.16": (4, 6, 8, 10, 12, 14, 16, 22, 24),
       "15.24": (24, 26, 28, 32, 40, 42, 48, 64)}


def _pads(name):
    return {p["number"]: p for p in SP.packages()[name]["pad_table"]["pads"]}


def test_the_dip_rows_are_kicads_land():
    for row, counts in DIP.items():
        for n in counts:
            name = f"DIP-{n}_W{row}mm"
            pads = _pads(name)
            assert sorted(pads, key=int) == [str(i) for i in range(1, n + 1)], name
            assert all((p["w"], p["h"], p["drill"], p["type"]) == (1.6, 1.6, 0.8, "tht") for p in pads.values()), name
            for i in range(1, n // 2 + 1):            # down the first column, back up the second: counter-clockwise
                assert (pads[str(i)]["x"], round(pads[str(i)]["y"], 2)) == (0.0, round(2.54 * (i - 1), 2)), (name, i)
                up = pads[str(n + 1 - i)]
                assert (up["x"], round(up["y"], 2)) == (float(row), round(2.54 * (i - 1), 2)), (name, i)
            assert SP.kicad_ref(name) == "Package_DIP:" + name
    assert len([n for n in SP.packages() if n.startswith("DIP-")]) == 29


def test_a_dip_is_picked_by_its_kicad_name_only():
    assert SP.footprint_for(["DIP-16_W7.62mm"], "U", "X")[0] == "DIP-16_W7.62mm"
    assert SP.footprint_for(["Package_DIP:DIP-40_W15.24mm"], "U", "X")[0] == "DIP-40_W15.24mm"
    text, _ = SP.build("DIP-8_W7.62mm")
    assert text.count("(pad ") == 8 and text.count("thru_hole") == 8 and "(drill 0.8)" in text
    # no row spacing, another land of the family, or a row KiCad draws another way: nothing
    for t in ("DIP-16", "DIP16", "16-PDIP", "PDIP-16", "16-DIP", "DIP-16_W7.62mm_LongPads", "DIP-16_W7.62mm_Socket",
              "DIP-16_W8.89mm_SMDSocket_LongPads", "DIP-32_W7.62mm", "DIP-16_W7.62", "SDIP-16", "DIP-5-6_W7.62mm"):
        assert SP.footprint_for([t], "U", "X")[0] is None, t


def test_sot553_and_the_eight_lead_sot23():
    for t in ("SOT-553", "SOT553", "SOT 553", "Package_TO_SOT_SMD:SOT-553"):
        assert SP.footprint_for([t], "U", "X")[0] == "SOT-553", t
    p = _pads("SOT-553")                                  # 1-3 down the left, 4 and 5 back up the right (no middle pad)
    assert sorted(p) == list("12345")
    assert [(p[k]["x"], p[k]["y"]) for k in "12345"] == [(-0.7125, -0.5), (-0.7125, 0.0), (-0.7125, 0.5),
                                                         (0.7125, 0.5), (0.7125, -0.5)]
    for t, name in (("TSOT-23-8", "TSOT-23-8"), ("TSOT23-8", "TSOT-23-8"), ("TSOT-23-8L", "TSOT-23-8"),
                    ("SOT-23-8", "SOT-23-8"), ("SOT23-8", "SOT-23-8")):
        assert SP.footprint_for([t], "U", "X")[0] == name, t
    assert SP._same_land(["TSOT-23-8", "SOT-23-8"])       # one copper: which of the two names is no risk
    p = _pads("TSOT-23-8")
    assert all((abs(q["x"]), q["w"], q["h"]) == (1.1375, 1.325, 0.5) for q in p.values())
    assert [p[k]["y"] for k in "12345678"] == [-0.975, -0.325, 0.325, 0.975, 0.975, 0.325, -0.325, -0.975]


def test_tsop_ii_44_is_kicads_land():
    name = "TSOP-II-44_10.16x18.41mm_P0.8mm"
    assert SP.footprint_for([name], "U", "X")[0] == name
    p = _pads(name)
    assert len(p) == 44 and all((abs(q["x"]), q["w"], q["h"]) == (5.5875, 1.525, 0.55) for q in p.values())
    assert (p["1"]["x"], p["1"]["y"], p["22"]["y"], p["23"]["x"], p["23"]["y"], p["44"]["y"]) == \
        (-5.5875, -8.4, 8.4, 5.5875, 8.4, -8.4)
    # the family name alone, or the count with no type II, names no land (TSOP type I and II share the count)
    for t in ("TSOP-44", "44-TSOP", "TSOP-II-44", "44-TSOP II", '44-TSOP (0.400", 10.16mm Width)'):
        assert SP.footprint_for([t], "U", "X")[0] is None, t


def test_what_the_name_does_not_fix_stays_out():
    # SOT-563 and SOT-666 are two KiCad lands with other copper under one distributor group; SOT-723's and
    # DIP-32_W7.62mm's KiCad courtyards are not what the builder draws, so they could not pass the table's own check
    for t in ("SOT-563", "SOT-666", "SOT-563, SOT-666", "SOT563", "SOT-723", "SOT723", "SOT-665", "SOT-5X3", "SOT-5"):
        assert SP.footprint_for([t], "U", "X")[0] is None, t
    for n in ("SOT-563", "SOT-666", "SOT-723", "DIP-32_W7.62mm", "TO-39-4", "TSOP-II-54_22.2x10.16mm_P0.8mm"):
        assert n not in SP.packages(), n
    # a second name beside the package that the table does not know: not understood, nothing built
    for t in ("SOT-553, SOT-665", "SOT-553, SOT-563", "SOT-553 (flat lead, 6 pin)", "SOT-23-8 (TSOT)"):
        assert SP.footprint_for([t], "U", "X")[0] is None, t


def test_a_lead_count_before_the_name_is_not_another_packages_land():
    # '8-SOT-23' (a distributor's count-first form, like '8-SOIC') is the eight-lead package, not the three-lead
    # SOT-23 the bare name stands for
    for t in ("8-SOT-23", "6-SOT-23", "5-SOT-23", "8-SOT23", "5-SOT-89", "6-SOD-123"):
        for kind in ("U", "Q", "D"):
            assert SP.footprint_for([t], kind, "X")[0] is None, (t, kind)
    assert SP.count_first_clash("8-SOT-23", "SOT-23") == 8 and SP.count_first_clash("3-SOT-23", "SOT-23") is None
    assert SP.count_first_clash('8-SOIC (0.154", 3.90mm Width)', "SOIC-8_3.9x4.9mm_P1.27mm") is None
    # its own count, or one more or less (a tab or an exposed pad counted), is as before
    for t, name in (("3-SOT-23", "SOT-23"), ("SOT-23", "SOT-23"), ("5-SOT-23-5", "SOT-23-5"), ("3-TO-220", "TO-220-3_Vertical"),
                    ("4-SOT-89", "SOT-89-3"), ("6-SC-74", "SC-74-6_1.55x2.9mm_P0.95mm")):
        assert SP.footprint_for([t], "U", "X")[0] == name, t


def test_review_1209_a_count_one_off_names_only_a_land_with_a_tab_or_exposed_pad():
    # F5: '6-SOT-553' named the five-lead SOT-553 (one either way was let through for every land). Only a tab or an
    # exposed pad may be counted as a lead or not; a land with neither is named by its own count alone
    from ecadlib import librarian as L
    for t in ("6-SOT-553", "4-SOT-553", "4-SOT-23", "2-SOT-23", "6-SOT-23-5", "4-SOT-23-5", "7-SOT-23-6", "7-SOT-23-8",
              "9-TSOT-23-8", "2-TO-220", "4-TO-220", "5-SOT-363", "4-SC-70-5", "7-SC-74", "1-SOD-123", "3-SOD-123"):
        for kind in ("U", "Q", "D"):
            assert SP.footprint_for([t], kind, "X")[0] is None, (t, kind)
            assert L.case_land(t, kind) is None, (t, kind)
    for t, name in (("5-SOT-553", "SOT-553"), ("3-SOT-23", "SOT-23"), ("5-SOT-23-5", "SOT-23-5"), ("8-SOT-23-8", "SOT-23-8"),
                    ("3-TO-220", "TO-220-3_Vertical"), ("6-SOT-363", "SOT-363_SC-70-6"), ("6-SC-74", "SC-74-6_1.55x2.9mm_P0.95mm")):
        assert SP.footprint_for([t], "U", "X")[0] == name, t
        assert L.case_land(t, "U") == name, t
    for t, name in (("4-SOT-89", "SOT-89-3"), ("3-SOT-89", "SOT-89-3")):   # its tab, or not
        assert SP.footprint_for([t], "U", "X")[0] == name, t
    assert SP.footprint_for(["2-SOT-89"], "U", "X")[0] is None   # never fewer leads (review 2026-12-09, test_minors_1209)
    assert L.case_land("2-SOD-123", "D") == "D_SOD-123"
    assert SP.count_first_clash("6-SOT-553", "SOT-553") == 6 and SP.count_first_clash("4-SOT-89", "SOT-89-3") is None
    assert SP.count_first_clash("SOT-553", "SOT-553") is None and SP.count_first_clash("", "SOT-553") is None
