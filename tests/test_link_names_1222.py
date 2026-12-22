"""Datasheet file names the first real run of the guessed links got wrong (2026-12-22: 88 dead Nexperia links, 72 NXP, 38
Diodes, 118 onsemi). Each link below is one KiCad's library or a distributor gives for that part. No network.
python3 -m tests.test_link_names_1222"""
from ecadlib import maker_links as ML

LINK = {"Nexperia": "https://assets.nexperia.com/documents/data-sheet/{}.pdf", "NXP": "https://www.nxp.com/docs/en/data-sheet/{}.pdf",
        "onsemi": "https://www.onsemi.com/pdf/datasheet/{}-d.pdf",
        "Diodes Incorporated": "https://www.diodes.com/assets/Datasheets/{}.pdf"}
REAL = [
    ("Nexperia", {"74HCT595D,118": "74HC_HCT595", "74AHC2G00DP": "74AHC_AHCT2G00", "74HC74PW-Q100,118": "74HC_HCT74_Q100",
                  "74HC161PW,118": "74HC161", "HEF4051BT,653": "HEF4051B", "NMUX1308PW": "NMUX1308", "PMV16XNR": "PMV16XN", "BSS138AKA/LF1R": "BSS138AKA",
                  "BZV55-B10,115": "BZV55_SER"}),
    ("NXP", {"LPC1112FHN33/102": "LPC111x", "LPC55S69JEV98K": "LPC55S6x", "LPC824M201JDH20": "LPC82x", "LM75BDP,118": "LM75B",
             "PCAL6408APW": "PCAL6408A", "PCA9552BS,118": "PCA9552", "MPL3115A2": "MPL3115A2"}),
    ("onsemi", {"NSVRB521S30T1G": "rb521s30t1", "MM5Z4678T5G": "mm5z4678t1", "MRA4003T3G": "mra4003t3", "NC7NZ17K8X": "nc7nz17", "FDP075N15A-F102": "fdp075n15a",
                "MC14541BDR2G": "mc14541b", "MC34063ADR2G": "mc34063a", "NTR4003NT1G": "ntr4003n", "MMBT3904LT1G": "mmbt3904lt1"}),
    ("Diodes Incorporated", {"AP7375-50W5-7": "AP7375", "AP2112K-3.3TRG1": "AP2112", "AP7361C-33E-13": "AP7361C",
                             "PAM2305AAB330": "PAM2305", "BSS138-7-F": "BSS138"}),
]


def test_the_makers_own_file_name_is_among_the_guesses():
    for maker, parts in REAL:
        for mpn, name in parts.items():
            got = [u for u, _ in ML.urls(mpn, [maker])]
            assert LINK[maker].format(name) in got, (mpn, got)


def test_nxp_and_nexperia_are_each_asked_only_for_what_they_have():
    """BOMs give either name for both; the other's site only answers 404."""
    for mpn, host in (("74HC595PW,118", "nexperia"), ("BUK7M10-40EX", "nexperia"), ("PCA9685PW,118", "nxp"), ("LPC1768FBD100", "nxp")):
        for maker in ("NXP", "Nexperia"):
            got = [u for u, _ in ML.urls(mpn, [maker])]
            assert got and all(host in u for u in got), (mpn, maker, got)
    both = " ".join(u for u, _ in ML.urls("QN9080C", ["NXP"]))                  # neither's known family: both are asked
    assert "nexperia" in both and "nxp" in both


def test_never_more_guesses_for_one_part_than_before():
    for maker, parts in REAL:
        assert all(1 <= len(ML.urls(m, [maker])) <= ML.MAX_GUESSES for m in parts), maker


if __name__ == "__main__":
    import sys
    from tests import run_all
    sys.exit(run_all.main(["test_link_names_1222"]))
