"""A land the part search's case fits but does not settle: the maker's drawing has to show it, else the part is held
(SI7021-A20-GM1R: '6-DFN (3x3)', two pitches; ESP32-S3-WROOM-1-N8R8: '41-SMD Module'; 2026-12-24). And what the pinout
drawing of such a part needs: NC and DNC are one pin, a pad's net and a pin's other name from the pin table's own row.
Plain functions: python3 -m tests.run_all test_land_by_drawing_1224"""
from ecadlib import kicad_land_check as KL, librarian as L, pin_drawing as PD
from tests.fixtures_lite import lite
from tests.test_kicad_land_check_1222 import SEEN, _Run, _looked, _st

DFN = "DFN-6-1EP_3x3mm_P1mm_EP1.5x2.4mm"
CASE, DEVICE = "6-WDFN Exposed Pad", "6-DFN (3x3)"
PADS = [str(n) for n in range(1, 42)]
MODULE = ("ESP32-S3-WROOM-1-N8R8", "ESP32-S3-WROOM-1", "41-SMD Module", "", "ESP32-S3-WROOM-1")


def test_what_a_case_leaves_open():
    assert L.case_leaves_open("SI7021-A20-GM1R", "Si7021-A20", CASE, DEVICE, DFN, PADS[:7]) == "the pitch"
    for case, device in ((CASE, "6-DFN (2x2)"), (CASE, ""), ("8-WDFN Exposed Pad", "8-DFN (3x3)"), ("6-WDFN", DEVICE), ("", DEVICE)):
        assert not L.case_leaves_open("SI7021-A20-GM1R", "Si7021-A20", case, device, DFN, PADS[:7]), (case, device)


def test_a_module_by_its_own_name_and_its_number_of_pads():
    assert L.case_leaves_open(*MODULE, PADS) == "the module's outline"
    mpn, name, case, device, land = MODULE
    assert not L.case_leaves_open("ESP32-S3-WROOM-1U-N8R8", name, case, device, land, PADS)      # the module without its antenna
    assert not L.case_leaves_open(mpn, name, case, device, land, PADS[:40])
    assert not L.case_leaves_open(mpn, name, case, device, "ESP32-S3-WROOM-2", PADS)
    assert not L.case_leaves_open(mpn, name, "Module", device, land, PADS)
    assert L.module_case({"src_dims": "mounting=Surface Mount | case=41-SMD Module"}) == "41-SMD Module"
    assert not L.module_case({"src_dims": "case=14-VFLGA Module"}) and not L.module_case({})


def _owed(why="the pitch"):
    return _st(f"kicad:Package_DFN_QFN:{DFN}", land_by_drawing={"land": DFN, "why": why})


@lite
def test_only_the_makers_drawing_settles_it(monkeypatch):
    size = "exposed_size 1.6 mm in the drawing, 1.5 mm in the pads"
    for v, held in (({"status": "maker", "why": []}, False), ({"status": "leads", "why": []}, False),
                    ({"status": "none", "why": ["no AI key to read the drawing with"]}, True),
                    ({"status": "unproven", "why": ["the leads' width"]}, True),
                    ({"status": "differs", "why": ["centres 2.8 mm in the drawing, 2.9 mm in the pads"]}, True),
                    ({"status": "unproven", "land": "differs", "off": .1, "why": [size]}, False),      # the same places, sizes a little off
                    ({"status": "unproven", "land": "differs", "off": .05, "why": [size, "pitch 0.95 mm in the drawing, 1 mm in the pads"]}, True),
                    ({"status": "unproven", "land": "differs", "off": .1, "why": []}, True)):
        st, _ = _looked(monkeypatch, v, _owed())
        assert bool(st["verify"]) is held, (v, st["verify"])
        plain, _ = _looked(monkeypatch, v, _st(f"kicad:Package_DFN_QFN:{DFN}"))
        assert v["status"] != "none" or not plain["verify"]                    # a land that is settled is asked no more than before


@lite
def test_no_drawing_check_no_release(monkeypatch):
    run, st = _Run(SEEN), _owed()
    run.rules = {"datasheet": {"pad_drawing_check": "off"}}
    run.kicad_land_drawn(st, {"name": "x", "parameters": []}, {}, {})
    assert run.asked == 0 and st["verify"] and "leaves the pitch open" in st["verify"][0]
    run, st = _Run(SEEN), _owed()                                              # a step with no sources to look with
    run.sources = []
    run.kicad_land_drawn(st, {"name": "x", "parameters": []}, {}, {})
    assert st["verify"]
    other = _st(land_by_drawing={"land": DFN, "why": "the pitch"})             # another land was built since: not asked of it
    assert KL.owes_proof(other) is None


def test_nc_and_dnc_are_one_pin():
    for a, b in (("NC", "DNC"), ("NC", "Do Not Connect"), ("DNC", "NC"), ("DNC", "DNC")):
        assert PD.same_pin("other", "3", a, b), (a, b)
    for a, b in (("NC", "SDA"), ("NC", ""), ("NC", "SCL/DNC"), ("DNC1", "EN"), ("SDA", "DNC")):
        assert not PD.same_pin("other", "3", a, b), (a, b)


ROWS = {11: "IO19 13 I/O/T RTC_GPIO19, GPIO19, U1RTS, USB_D-\nIO20 14 I/O/T GPIO20, USB_D+", 12: "GND 40 P GND\nEPAD 41 P GND", 41: "EPAD 41\nUSB_D-"}


def test_a_name_from_the_pin_tables_own_row():
    assert PD.row_function(ROWS, "13", "USB_D-", "IO19") and PD.row_function(ROWS, "14", "USB_D+", "IO20")
    for n, name, label in (("14", "USB_D-", "IO19"), ("13", "USB_D+", "IO19"), ("13", "USB_D", "IO19"), ("13", "", "IO19"),
                           ("13", "USB_D-", ""), ("13", "USB_D-", "IO20"), ("13", "GPIO19, U1RTS", "IO19")):
        assert not PD.row_function(ROWS, n, name, label), (n, name, label)
    assert not PD.row_function({**ROWS, 20: "IO19 15 I/O/T GPIO19, USB_D-"}, "13", "USB_D-", "IO19")      # another package's table


def test_the_pads_net_from_its_row():
    assert PD.pad_row(ROWS, "41") == "GND"
    assert PD.pad_row({1: "EPAD 41 P GND\nEPAD 41 P VSS"}, "41") is None
    for text in ("EPAD 41 is not connected", "EPAD 41 NC", "EPAD 41", "EPAD 41 P GND or VSS", "EPAD 4 P GND", ""):
        assert PD.pad_row({1: text}, "41") is None, text
