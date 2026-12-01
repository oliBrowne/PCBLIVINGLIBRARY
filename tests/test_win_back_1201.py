"""Parts held since #307 (the assistant's own second read is self-checked) won back by checks that do not read a
model's answer (2026-12-01, "Win back parts held by self-check rule").

1. A pinout drawing's long name left of its number (PIC12F1572, Microchip DS40001723D p3: 'RA3/MCLR/VPP 4') starts
   more than 60 pt left of the number, though its end sits beside it. figure_lines measured from where the name
   starts, so the pin was dropped and the drawing named 7 of 8 pins. The gap is now measured between the name's and
   the number's nearer edges."""
from ecadlib import pin_text as PT

# PIC12F1572 (Microchip DS40001723D, page 3, "Pin Diagram - 8-Pin PDIP, SOIC, DFN, MSOP, UDFN") as pypdf places it
PIC = [(215.5, 562.2, "RA3/MCLR/VPP", 7.92), (256.4, 585.1, "RA4", 7.92), (256.4, 605.6, "RA5", 7.92),
       (257.4, 626.2, "VDD", 7.92), (286.3, 625.9, "1", 7.92), (286.3, 605.5, "2", 7.92), (286.3, 584.7, "3", 7.92),
       (286.3, 562.3, "4", 7.92), (345.7, 626.5, "8", 7.92), (345.7, 606.3, "7", 7.92), (345.7, 584.6, "6", 7.92),
       (345.7, 563.2, "5", 7.92), (362.9, 626.2, "VSS", 7.92), (362.9, 606.2, "RA0/ICSPDAT", 7.92),
       (362.9, 584.5, "RA1/ICSPCLK", 7.92), (362.9, 563.1, "RA2", 7.92)]
PIC_PINS = [("1", "VDD"), ("2", "RA5"), ("3", "RA4"), ("4", "RA3/MCLR/VPP"), ("5", "RA2"), ("6", "RA1/ICSPCLK"),
            ("7", "RA0/ICSPDAT"), ("8", "VSS")]


def test_a_long_name_left_of_its_number_is_paired_by_its_near_end():
    (lines,) = PT.figure_lines(PIC)
    assert sorted(lines.splitlines()) == sorted(f"{nm} {n}" for n, nm in PIC_PINS), lines
    assert PT.check({3: ""}, PIC_PINS, figures=[(3, lines)])["status"] == "agreed"


def test_a_long_name_is_still_not_given_to_the_number_on_its_far_side():
    """The name's far end does not count: 'RA3/MCLR/VPP' never goes to pin 5 across the body, and swapped pins
    never agree."""
    (lines,) = PT.figure_lines(PIC)
    assert "RA3/MCLR/VPP 5" not in lines
    swapped = [(n, {"RA2": "RA3/MCLR/VPP", "RA3/MCLR/VPP": "RA2"}.get(nm, nm)) for n, nm in PIC_PINS]
    assert PT.check({3: ""}, swapped, figures=[(3, lines)])["status"] != "agreed"


def test_a_long_name_far_from_any_number_is_still_left_out():
    """60 pt from the name's near end to the number, as before from its start: a label across the page is no pin's."""
    far = [r if r[2] != "RA3/MCLR/VPP" else (150.0, 562.2, "RA3/MCLR/VPP", 7.92) for r in PIC]
    (lines,) = PT.figure_lines(far)
    assert "RA3/MCLR/VPP" not in lines


# 2. A datasheet read's two-pad inductor land, checked against KiCad's land for the part's series. Since #307 the
#    assistant's own second read is self-checked, so these lands had no independent check. KiCad's land is found from
#    the MPN and the maker (never from the read), and only ever CHECKS the read's land: it is no land choice
#    (footprint_by_series keeps its stricter rules).
from ecadlib import librarian as L


def _lib(*names):
    k = L.KiCadLibrary.__new__(L.KiCadLibrary)
    k.footprints = {n: ["Inductor_SMD"] for n in names}
    k.symbols = {}
    return k


INDUCTORS = ("L_Taiyo-Yuden_NR-30xx", "L_Taiyo-Yuden_NR-40xx", "L_Taiyo-Yuden_NR-30xx_HandSoldering",
             "L_Coilcraft_XxL4020", "L_Coilcraft_XAL4020-XXX", "L_Wuerth_WE-TPC-3816", "L_Bourns_SRN6045TA",
             "L_1210_3225Metric", "L_CommonModeChoke_Bourns_SRF1260", "L_Bourns-SRN4018")


def test_series_lands_from_the_mpn_with_kicad_wildcards():
    lib = _lib(*INDUCTORS)
    assert lib.series_lands("NR3015T2R2M", "Taiyo Yuden") == ["Inductor_SMD:L_Taiyo-Yuden_NR-30xx"]
    assert lib.series_lands("XFL4020-102MEB", "Coilcraft") == ["Inductor_SMD:L_Coilcraft_XxL4020"]
    assert lib.series_lands("SRN4018-100M", "Bourns Inc.") == ["Inductor_SMD:L_Bourns-SRN4018"]


def test_series_lands_never_match_another_series_or_maker():
    lib = _lib(*INDUCTORS)
    assert lib.series_lands("NRS4018T100MDGJ", "Taiyo Yuden") == []      # NRS is not the NR series
    assert lib.series_lands("NR30151T2R2M", "Taiyo Yuden") == []         # 'NR3015' + a digit: another number
    assert lib.series_lands("NR3015T2R2M", "Bourns") == []               # KiCad's land is another maker's
    assert lib.series_lands("SRN6045-100M", "Bourns") == []              # SRN6045TA is another series
    assert lib.series_lands("SRF1260-100M", "Bourns") == []              # a common-mode choke's land
    assert lib.series_lands("NR3015T2R2M", "") == []                     # no maker: nothing to hold it to


def _land(gap, w=2.7, l=0.8):
    c = gap / 2 + l / 2
    return ('(footprint "X" (layer "F.Cu")\n'
            f'  (pad "1" smd rect (at {-c:.3f} 0) (size {l} {w}) (layers "F.Cu" "F.Paste" "F.Mask"))\n'
            f'  (pad "2" smd rect (at {c:.3f} 0) (size {l} {w}) (layers "F.Cu" "F.Paste" "F.Mask"))\n)\n')


SELF = {"mode": "auto", "status": "self-checked", "uncompared": ["terminal_width"],
        "checks": [{"source": "second read", "via": "assistant", "status": "agreed", "against": "second read",
                    "agreed": ["body_length"], "same_pages": "your assistant"}]}


def test_kicads_series_land_that_is_the_reads_land_is_an_independent_agreement():
    got = L.series_land_check(SELF, _land(1.4), [("Inductor_SMD:L_Taiyo-Yuden_NR-30xx", _land(1.4))])
    assert got, got
    rec, ref, how = got
    assert rec["status"] == "agreed" and ref == "Inductor_SMD:L_Taiyo-Yuden_NR-30xx"
    assert "uncompared" not in rec and rec["checks"][-1]["source"] == "kicad land"
    assert rec["checks"][0] == SELF["checks"][0]                   # the self-check is kept, as it was


def test_kicads_series_land_that_differs_confirms_nothing():
    assert L.series_land_check(SELF, _land(1.4), [("Inductor_SMD:L_X", _land(2.0))]) is None
    assert L.series_land_check(SELF, _land(1.4, w=2.7), [("Inductor_SMD:L_X", _land(1.4, w=3.2))]) is None


def test_a_disagreement_is_never_overruled():
    for st in ("disagreed", "skipped", "agreed"):
        assert L.series_land_check(dict(SELF, status=st), _land(1.4), [("Inductor_SMD:L_X", _land(1.4))]) is None


# 3. A transistor's terminals spelt out by one source and as letters by the other: the read's 'Gate' / 'Source' /
#    'Drain' against a pinout drawing's 'G 1 / S 2 / D 3' (onsemi NTR4003N, page 1) is the same pinout.
NTR = "G 1\nD 3\nS 2"


def test_terminal_words_and_letters_are_one_name():
    pins = [("1", "Gate"), ("2", "Source"), ("3", "Drain")]
    assert PT.check({1: ""}, pins, figures=[(1, NTR)])["status"] == "agreed"
    assert PT.check({1: "Gate 1\nSource 2\nDrain 3"}, [("1", "G"), ("2", "S"), ("3", "D")])["status"] == "agreed"


def test_terminal_words_never_hide_a_swap():
    swapped = [("1", "Gate"), ("2", "Drain"), ("3", "Source")]
    assert PT.check({1: ""}, swapped, figures=[(1, NTR)])["status"] != "agreed"
    assert PT.check({1: ""}, [("1", "Base"), ("2", "Source"), ("3", "Drain")], figures=[(1, NTR)])["status"] != "agreed"


# 4. The same check with KiCad's land that the part search's device package names exactly ('SOT-563' for TI's
#    TPS61023DRLR, 'TSOT-23-8' for MPS's MP2143DJ), when that land is outside the checked standard table. The part
#    search is a source independent of the read; the land only CHECKS the read's land, it is never built instead.
def test_the_part_searchs_device_package_names_a_kicad_land_to_check_with():
    assert L.searched_land("SOT-563, SOT-666", "SOT-563") == "Package_TO_SOT_SMD:SOT-563"
    assert L.searched_land("SOT-23-8 Thin, TSOT-23-8", "TSOT-23-8") == "Package_TO_SOT_SMD:TSOT-23-8"


def test_no_land_when_the_case_and_device_disagree_or_the_name_is_ambiguous():
    assert L.searched_land("8-SOIC (0.154\", 3.90mm Width)", "TSOT-23-8") is None   # the case lists another package
    assert L.searched_land("TO-236-3, SC-59, SOT-23-3", "SOT-23-3") is None          # KiCad's SOT-23-3 is MO-178
    assert L.searched_land("", "") is None and L.searched_land("Nonstandard", "3816") is None


def test_two_names_both_touching_a_number_are_not_guessed_between():
    """Measured edge to edge, two names can both sit at gap 0 from a number: as near as each other, so neither."""
    runs = [(100.0, 100.0, "1", 8.0), (100.0, 90.0, "2", 8.0), (100.0, 80.0, "3", 8.0),
            (90.0, 100.0, "AB", 8.0), (104.0, 100.0, "CD", 8.0), (80.0, 90.0, "GND", 8.0), (80.0, 80.0, "OUT", 8.0)]
    (lines,) = PT.figure_lines(runs)
    assert "AB" not in lines and "CD" not in lines and "GND 2" in lines, lines
