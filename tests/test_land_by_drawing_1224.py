"""A land the part search's case fits but does not settle: the maker's drawing has to show it, else the part is held
(SI7021-A20-GM1R: '6-DFN (3x3)', two pitches; ESP32-S3-WROOM-1-N8R8: '41-SMD Module'; 2026-12-24). And what the pinout
drawing of such a part needs: NC and DNC are one pin, a pad's net and a pin's other name from the pin table's own row.
Plain functions: python3 -m tests.run_all test_land_by_drawing_1224"""
from ecadlib import drawing_check as DC, kicad_land_check as KL, librarian as L, pin_drawing as PD
from tests.fixtures_lite import lite
from tests.test_drawing_check_1222 import H, V, dim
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


def _leads(pitch, who="yes", page=20, w=(.35, .45), but=()):
    return {"pads_drawn": 7, "unit": "mm", "for_part": who, "page": page, "dims": [d for d in (
        dim("lead_span", H, 3.0), dim("body", H, 3.0), dim("body", V, 3.0), dim("lead_width", V, None, *w), dim("lead_length", H, None, .35, .45),
        dim("lead_pitch", V, pitch), dim("exposed_size", H, 1.5), dim("exposed_size", V, 2.4)) if d["kind"] not in but]}


def _land(pitch, who="yes", page=21, ep=(1.6, 2.5), h=.45, but=(), **more):
    return {"pads_drawn": 7, "unit": "mm", "for_part": who, "page": page, "pad_shape": "plain", "dims": [d for d in (
        dim("pad_size", H, .85), dim("pad_size", V, h), dim("pitch", V, pitch), dim("centres", H, 2.9),
        dim("exposed_size", H, ep[0]), dim("exposed_size", V, ep[1])) if d["kind"] not in but], **more}


def _pads(pitch=1.0):
    row = [{"num": str(k + 1), "c": (-1.45, (k - 1) * pitch), "s": (.8, .4), "ep": False, "hole": (0, 0)} for k in range(3)]
    return row + [dict(p, num=str(6 - k), c=(1.45, p["c"][1])) for k, p in enumerate(row)] + \
        [{"num": "7", "c": (0, 0), "s": (1.5, 2.4), "ep": True, "hole": (0, 0)}]


def test_what_shows_a_land():
    """Every drawing said to be this part's has the pads at these places, the pitch printed (review and stress test of #528)."""
    P, W = "pitch", (.25, .35)
    for lands, outlines, shown in (
            ([_land(1)], [], True), ([], [_leads(1)], True), ([_land(1)], [_leads(1)], True),
            ([_land(.95)], [], False), ([], [_leads(.95)], False), ([], [_leads(.95, w=W)], False), ([], [], False),
            ([_land(1, but=(P,))], [], False), ([_land(.65, h=.35, but=(P,))], [_leads(.65, w=W, but=("lead_pitch",))], False),
            ([], [_leads(1, but=("lead_pitch",))], False), ([_land(1, but=("centres",))], [], False),
            ([_land(1), _land(.65, page=22)], [], False), ([], [_leads(1), _leads(.65, page=22)], False), ([_land(1)], [_leads(.65)], False),
            ([_land(1, "unclear")], [], False), ([], [_leads(1, "unclear")], False), ([_land(1, "no")], [_leads(1, "no")], False),
            ([_land(1, generic=True)], [], False)):
        assert DC.shown(_pads(), {"status": "read", "lands": lands, "outlines": outlines}) is shown, (lands, outlines)
    # no pitch, but the length of the row, which says it as well (stress test of #528)
    for lengths, shown in (((2.0,), True), ((1.98,), True), ((1.9,), False), ((2.0, 1.9), False)):
        one = _leads(1, but=("lead_pitch",))
        one["dims"] += [dim("lead_row_length", V, x) for x in lengths]
        assert DC.shown(_pads(), {"status": "read", "lands": [], "outlines": [one]}) is shown, lengths
    assert not DC.shown(_pads(.95), {"status": "read", "lands": [], "outlines": [_leads(1)]})


@lite
def test_only_the_makers_drawing_settles_it(monkeypatch):
    for v, shown, held in (({"status": "maker", "why": []}, True, False), ({"status": "leads", "why": []}, True, False),
                           ({"status": "leads", "why": []}, False, True), ({"status": "maker", "why": []}, False, True),
                           ({"status": "none", "why": ["no AI key to read the drawing with"]}, False, True),
                           ({"status": "unproven", "why": ["the leads' width"]}, False, True),
                           ({"status": "differs", "why": ["centres 2.8 mm in the drawing, 2.9 mm in the pads"]}, True, True),
                           ({"status": "unproven", "land": "differs", "off": .1, "why": ["exposed_size"]}, True, False),
                           ({"status": "unproven", "land": "differs", "off": .1, "why": ["exposed_size"]}, False, True)):
        monkeypatch.setattr(DC, "shown", lambda *a, shown=shown: shown)
        st, _ = _looked(monkeypatch, v, _owed())
        assert bool(st["verify"]) is held, (v, shown, st["verify"])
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


def test_prose_and_other_pins_names_are_no_functions():
    """Review of #528: INA226's own sheet excused a symbol that swaps A0 and SCL."""
    ina = {3: "A0 2 Digital input Address pin. Connect to GND, SCL, SDA, or VS.\nSCL 5 Digital input Serial bus clock line, open-drain input."}
    assert not PD.row_function(ina, "2", "SCL", "A0") and not PD.row_function(ina, "2", "SDA", "A0")
    row = "A0 2 GND, SCL, SDA, VS"
    assert PD.row_function({1: row}, "2", "SCL", "A0")
    assert not PD.row_function({1: row}, "2", "SCL", "A0", {"A0", "SCL"})                 # the drawing has a pin of that name
    assert not PD.row_function({1: row + "\nSCL 5 I Clock"}, "2", "SCL", "A0")            # ... or the table
    assert not PD.row_function({1: row + "\nA1 1 GND, SCL, SDA, VS"}, "2", "SCL", "A0")   # ... or two pins list it
    for name in ("GND", "VS"):
        assert not PD.row_function({1: row}, "2", name, "A0"), name
    for more in ("A0 2 see text", "A0 7 GND, SCL"):
        assert not PD.row_function({1: row, 9: more}, "2", "SCL", "A0"), more


def test_the_pads_net_from_its_row():
    assert PD.pad_row(ROWS, "41") == "GND"
    assert PD.pad_row({1: "EPAD 41 P GND\nEPAD 41 P VSS"}, "41") is None
    for text in ("EPAD 41 is not connected", "EPAD 41 NC", "EPAD 41", "EPAD 41 P GND or VSS", "EP 41 See", "EP 41 Thermal", "EP 41 FLOAT", "EP 41 SW", "EPAD 4 P GND", ""):
        assert PD.pad_row({1: text}, "41") is None, text
