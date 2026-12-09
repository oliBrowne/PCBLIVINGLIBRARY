"""The 44-lead 400 mil TSOP type II (run 2026-12-06: IS62WV51216EBLL-45TLI, DigiKey case '44-TSOP (0.400", 10.16mm
Width)', device package '44-TSOP II', had no footprint source beside the datasheet read). The case gives the count and
the body width, the device package the type: both together name KiCad's TSOP-II-44_10.16x18.41mm_P0.8mm (drawn from
ISSI's own outline), now in the checked table. Either alone, another count, or leads removed: nothing.
python3 -m tests.run_all test_tsop2_case_1207"""
from ecadlib import librarian as L, stdparts as SP

NAME = "TSOP-II-44_10.16x18.41mm_P0.8mm"
CASE = '44-TSOP (0.400", 10.16mm Width)'


def test_case_and_device_package_together_name_the_land():
    for device in ("44-TSOP II", "44-TSOP-II", "44-TSOPII", "44-TSOP2", "TSOP-II-44", "TSOP II-44", "44-tsop ii"):
        assert SP.tsop2_land(CASE, device) == NAME, device
        assert L.case_or_device_land(CASE, device, "U") == NAME, device
    r = L.resolve_standard([], CASE, "44-TSOP II", "U", "IS62WV51216EBLL-45TLI", "IC SRAM 8MBIT PARALLEL 44TSOP II")
    assert r["footprint"] == NAME and r["kicad_ref"] == "Package_SO:" + NAME and r["symbol"] is None, r
    assert "44-TSOP II" in r["fp_how"]


def test_either_alone_or_another_count_names_nothing():
    for case, device in ((CASE, ""), (CASE, "44-TSOP"), (CASE, "44-TSOP I"), (CASE, "44-TSOP III"), (CASE, "TSOP II"),
                         (CASE, "54-TSOP II"), (CASE, "40-TSOP II"), (CASE, "44-TSSOP"), (CASE, "44-SOJ"),
                         ("", "44-TSOP II"), ("44-TSOP", "44-TSOP II"),
                         ('44-TSOP (0.400", 10.16mm Width), 40 Leads', "44-TSOP II"),      # leads removed
                         ('44-TSOP (0.400", 10.16mm Width) Exposed Pad', "44-TSOP II"),
                         ('44-TSOP (0.300", 7.62mm Width)', "44-TSOP II"),
                         ('54-TSOP (0.400", 10.16mm Width)', "54-TSOP II"),                # rows the table lacks
                         ('32-TSOP (0.400", 10.16mm Width)', "32-TSOP II"),
                         ('66-TSSOP (0.400", 10.16mm Width)', "66-TSOP II"),
                         ('48-TFSOP (0.724", 18.40mm Width)', "48-TSOP I"),                # type I: the long side
                         ('44-SOJ (0.400", 10.16mm Width)', "44-SOJ")):
        assert SP.tsop2_land(case, device) is None, (case, device)
        assert L.resolve_standard([], case, device, "U", "X", "IC SRAM")["footprint"] is None, (case, device)


def test_the_land_fits_the_outline_a_datasheet_prints():
    # ISSI's 44-pin TSOP-II: 0.8 mm pitch, 11.76 mm over the leads, 0.5 mm feet; another package's read holds the land
    read = {"package_type": "gullwing", "pin_count": 44, "pitch": {"nom": 0.8}, "lead_span": {"nom": 11.76},
            "terminal_length": {"nom": 0.5}, "terminal_width": {"nom": 0.375}, "body_width": {"nom": 10.16},
            "body_length": {"nom": 18.41}}
    land = SP.build(NAME)[0]
    assert L.read_land_clash(read, land, NAME) is None
    assert "pitch" in L.read_land_clash(dict(read, pitch={"nom": 0.65}), land, NAME)
    assert "48 pins" in L.read_land_clash(dict(read, pin_count=48), land, NAME)
    assert "lead span" in L.read_land_clash(dict(read, lead_span={"nom": 13.4}), land, NAME)
