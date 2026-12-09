"""A plain DIP is built from the part search's case (run 2026-12-06: MAX232ECPE+ '16-DIP (0.300", 7.62mm)',
MAX7219CNG+, AQY212EH had no footprint source beside the datasheet read, though a DIP's land is its pin count and row
spacing: KiCad's DIP-n_W7.62mm, now in the checked table). Only the plain moulded DIP: a shrink, ceramic or bridge
body, a module, a display, a device package of another count or kind, and a row the table lacks stay as they were.
And where this part's datasheet was read, the read is compared with the DIP land (librarian.dip_read_clash): another
row spacing, pitch or numbering, pads that are not through-hole, a printed hole or lead larger than the land's hole.
python3 -m tests.run_all test_dip_case_1207"""
from ecadlib import datasheet as D, footprint_adv as FA, librarian as L, stdparts as SP


def R(case, device="", kind="U", desc="IC", **line):
    return L.resolve_standard([], case, device, kind, "X", desc, **line)["footprint"]


def test_a_plain_dip_case_builds_kicads_dip_land():
    assert R('16-DIP (0.300", 7.62mm)', "16-PDIP", "U", "Dual RS232 driver/receiver, 5V supply") == "DIP-16_W7.62mm"
    assert R('24-DIP (0.300", 7.62mm)', "24-PDIP", "U", "8-Digit LED Display Driver",
             search="IC DRVR 7 SEGMENT 8 DIGIT 24DIP") == "DIP-24_W7.62mm"       # an IC that drives a display
    assert R('4-DIP (0.300", 7.62mm)', "4-DIP", None, "SSR RELAY SPST-NO 550MA 0-60V") == "DIP-4_W7.62mm"
    assert R('28-DIP (0.300", 7.62mm)', "28-SPDIP") == "DIP-28_W7.62mm"          # the skinny DIP: 2.54 mm pitch
    assert R('40-PDIP (0.600", 15.24mm)', "40-PDIP") == "DIP-40_W15.24mm"
    assert R('8-DIP (0.400", 10.16mm)', "", None, "OPTOISO 5KV TRANS 8DIP") == "DIP-8_W10.16mm"
    assert R('16-DIP (0.300", 7.62mm)', "16-PDIP", "Q", "TRANS 7NPN DARL 50V 0.5A 16DIP") == "DIP-16_W7.62mm"
    r = L.resolve_standard([], '16-DIP (0.300", 7.62mm)', "16-PDIP", "U", "X", "IC")
    assert r["kicad_ref"] == "Package_DIP:DIP-16_W7.62mm" and "16-PDIP" in r["fp_how"] and r["symbol"] is None


def test_what_is_not_the_plain_moulded_dip_stays_unbuilt():
    for case, device, kind, desc in (
            ('32-DIP (0.300", 7.62mm)', "32-PDIP", "U", "IC SRAM"),                     # a row the table lacks
            ('28-DIP (0.400", 10.16mm)', "28-PDIP", "U", "IC MCU"),
            ('28-SDIP (0.400", 10.16mm)', "28-SDIP", "U", "IC MCU"),                    # shrink: 1.778 mm pitch
            ('64-SDIP (0.750", 19.05mm)', "", "U", "IC MCU"),
            ('24-DIP (0.300", 7.62mm)', "24-SDIP", "U", "IC MCU"),                      # ...filed under a plain case
            ('24-DIP (0.300", 7.62mm)', "24-PSDIP", "U", "IC MCU"),
            ('24-DIP (0.300", 7.62mm)', "", "U", "IC MCU 8BIT SHRINK DIP"),
            ('24-DIP (0.300", 7.62mm)', "", "U", "IC MCU 8BIT 1.778mm pitch"),
            ('8-CDIP (0.300", 7.62mm)', "8-CERDIP", "U", "IC OPAMP"),                   # ceramic, side-brazed
            ('8-DIP (0.300", 7.62mm)', "8-CERDIP", "U", "IC OPAMP"),
            ('4-EDIP (0.300", 7.62mm)', "", "D", "BRIDGE RECT 1PHASE 1KV 1A"),          # a bridge: 5.08 mm pitch
            ('4-DIP (0.300", 7.62mm)', "4-DIP", "D", "BRIDGE RECT 1PHASE 1KV 1A 4DIP"),
            ('4-DIP (0.300", 7.62mm)', "4-DIP", None, "BRIDGE RECT 1PHASE 1KV 1A 4DIP"),
            ('10-DIP (0.300", 7.62mm)', "", None, 'DISPLAY 7SEG 0.3" SGL RED 10DIP'),   # a display's face
            ('10-DIP (0.300", 7.62mm)', "", "LED", "LED BAR GRAPH 10-SEG RED"),
            ('20-DIP (0.300", 7.62mm)', "", None, "LED BAR GRAPH 10-SEGMENT RED"),
            ('14-DIP (0.300", 7.62mm), 8 Leads', "", None, "RELAY REED SPST 500MA 5V"),  # leads removed
            ('14-DIP (0.300", 7.62mm)', "", None, "RELAY REED SPST 500MA 5V"),
            ('14-DIP (0.300", 7.62mm)', "", None, "XTAL OSC XO 10.0000MHZ TTL"),
            ('8-DIP (0.300", 7.62mm)', "8-DIP", None, "SWITCH SLIDE DIP SPST 4POS"),
            ('24-DIP Module', "", "U", "DC DC CONVERTER 5V 1W"),
            ('24-DIP (0.600", 15.24mm)', "", "U", "DC DC CONVERTER MODULE 5V 1W"),
            ('16-DIP (0.300", 7.62mm)', "", "U", "CONN IC DIP SOCKET 16POS TIN"),
            ('16-DIP (0.300", 7.62mm)', "16-SOIC", "U", "IC"),                          # device: another package
            ('16-DIP (0.300", 7.62mm)', "14-PDIP", "U", "IC"),                          # ...another count
            ('16-DIP (0.300", 7.62mm)', "16-DIP Module", "U", "IC"),
            ('16-DIP (0.400", 7.62mm)', "", "U", "IC"),                                 # inches and mm disagree
            ('16-DIP (0.300", 7.62mm) Formed Leads', "", "U", "IC"),
            ('8-DIP (0.300", 7.62mm) Gull Wing', "8-SMD", "U", "OPTOISO"),
            ('16-DIP', "16-PDIP", "U", "IC"), ("DIP", "", "U", "IC"),                   # no row spacing
            ('16-DIP (0.300", 7.62mm)', "", "R", "RES ARRAY 8 RES 10K OHM 16DIP"),      # (the generic two-pin symbol's
            ('16-DIP (0.300", 7.62mm)', "", "R", ""),                                   # kinds: never on a DIP land)
            ('16-DIP (0.300", 7.62mm)', "16-PDIP", "C", "CAP ARRAY"), ('16-DIP (0.300", 7.62mm)', "", "L", "DELAY LINE")):
        assert R(case, device, kind, desc) is None, (case, device, kind, desc)
    # the description of the same search counts too
    assert R('10-DIP (0.300", 7.62mm)', "", None, "", search='DISPLAY 7SEG 0.3" SGL RED 10DIP') is None
    ok, why = SP.dip_plain('4-DIP (0.300", 7.62mm)', "4-DIP", "D", "BRIDGE RECT")
    assert not ok and "kind D" in why
    for kind in ("R", "C", "CP", "L", "LED", "D", "F"):                # no generic two-pin symbol lands on a DIP this way
        r = L.resolve_standard([], '16-DIP (0.300", 7.62mm)', "16-PDIP", kind, "X", "")
        assert r["footprint"] is None, kind


def test_the_case_still_names_the_land_for_checks_that_build_nothing():
    # case_land as before (a KiCad symbol's own DIP land is confirmed by the case, even a row the table lacks)
    assert L.case_land('32-DIP (0.300", 7.62mm)', "U") == "DIP-32_W7.62mm"
    assert L.case_land('28-DIP (0.300", 7.62mm)', "U") == "DIP-28_W7.62mm"
    assert L.case_land('28-SDIP (0.400", 10.16mm)', "U") is None
    assert SP.dip_case('8-PDIP (0.300", 7.62mm)') == "DIP-8_W7.62mm" and SP.dip_case("8-DIP") is None


# ---- the read of this part's datasheet against the DIP land ------------------------------------------------------
def dip(n=16, row=7.62, unit="mm", hole=0.889, pad=1.651, pitch=2.54, **kw):
    f = FA.UNIT[unit]
    s = {"package_type": "custom", "name": f"DIP-{n}", "pin_count": n, "pitch": pitch, "unresolved": ["drill"],
         "pad_table": {"unit": unit, "y_axis": "down", "origin": "pin1",
                       "default_pad": {"type": "tht", "drill": hole / f, "d": pad / f, "shape": "circle"},
                       "arrays": [{"count": n // 2, "x": 0, "y": 0, "dx": 0, "dy": pitch / f, "first_number": 1},
                                  {"count": n // 2, "x": row / f, "y": (n // 2 - 1) * pitch / f, "dx": 0,
                                   "dy": -pitch / f, "first_number": n // 2 + 1}],
                       "body": {"x1": 0.635 / f, "y1": -0.78 / f, "x2": (row - 0.635) / f,
                                "y2": ((n // 2 - 1) * pitch + 0.78) / f}}}
    s.update(kw)
    return s


def clash(spec, name="DIP-16_W7.62mm"):
    return L.read_land_clash(spec, SP.build(name)[0], name)


def test_a_read_that_is_this_dip_says_nothing():
    assert clash(dip()) is None
    assert clash(dip(unit="in")) is None
    assert clash(dip(row=7.94)) is None                                # the row read at the lead shoulders
    assert clash(dip(hole=0.8, unresolved=[])) is None                 # the datasheet's own 0.8 mm hole
    assert clash(dip(hole=1.0)) is None                                # a hole the read guessed (unresolved) is no fact
    assert clash(dip(terminal_width={"min": 0.36, "max": 0.56})) is None
    turned = dip()                                                     # drawn with its rows across the page
    turned["pad_table"]["arrays"] = [{"count": 8, "x": 0, "y": 7.62, "dx": 2.54, "dy": 0, "first_number": 1},
                                     {"count": 8, "x": 7 * 2.54, "y": 0, "dx": -2.54, "dy": 0, "first_number": 9}]
    assert clash(turned) is None
    bare = dip()                                                       # positions only, no pad or hole size
    bare["pad_table"]["default_pad"] = {"type": "tht"}
    assert clash(bare) is None
    assert clash(dip(n=4), "DIP-4_W7.62mm") is None and clash(dip(n=40, row=15.24), "DIP-40_W15.24mm") is None


def test_a_read_of_another_package_holds_the_dip_land():
    assert "other places" in clash(dip(row=10.16))                     # the 400 mil row
    assert "other places" in clash(dip(row=8.4))
    assert "1.78 mm apart" in clash(dip(pitch=1.778))                  # a shrink DIP
    assert "5.08 mm apart" in clash(dip(n=4, pitch=5.08), "DIP-4_W7.62mm")    # a bridge rectifier's pins
    assert "2 mm apart" in clash(dip(n=4, pitch=2.0), "DIP-4_W7.62mm")
    assert "14 pins" in clash(dip(n=14))
    assert "1 mm hole" in clash(dip(hole=1.0, unresolved=[]))          # printed, and larger than the land's 0.8 mm
    assert "0.9 mm wide" in clash(dip(terminal_width={"min": 0.7, "max": 0.9}))
    mirrored = dip()                                                   # numbered clockwise: pin 1 on the other row
    mirrored["pad_table"]["arrays"] = [{"count": 8, "x": 7.62, "y": 0, "dx": 0, "dy": 2.54, "first_number": 1},
                                       {"count": 8, "x": 0, "y": 7 * 2.54, "dx": 0, "dy": -2.54, "first_number": 9}]
    assert "other places" in clash(mirrored)
    below = dip()                                                      # the same table said to be seen from below
    below["pad_table"]["view"] = "bottom"
    assert "other places" in clash(below)
    smd = dip()                                                        # the gull-wing form of the family
    smd["pad_table"]["default_pad"] = {"type": "smd", "w": 1.5, "h": 0.6}
    assert "not through-hole" in clash(smd)
    odd = dip()                                                        # pins 1-8 and 11-18: not the land's numbers
    odd["pad_table"]["arrays"][1]["first_number"] = 11
    assert "pins numbered" in clash(odd)
    gull = {"package_type": "gullwing", "pin_count": 16, "pitch": {"nom": 1.27}, "lead_span": {"nom": 6.0},
            "terminal_length": {"nom": 0.8}, "terminal_width": {"nom": 0.4}, "body_width": {"nom": 3.9},
            "body_length": {"nom": 9.9}}
    assert "1.27 mm pitch" in clash(gull)                              # the SOIC of the family (the older check)
    for line in (clash(dip(row=10.16)), clash(smd), clash(dip(hole=1.0, unresolved=[]))):
        assert line.startswith("footprint: the land built is DIP-16_W7.62mm but this part's datasheet read gives ")
        assert line.endswith(": check which package the part has")


def test_only_a_dip_land_is_judged_this_way():
    # a through-hole land that is no DIP (TO-220, an axial diode) and a read with no pad table: nothing new
    assert L.dip_read_clash(dip(n=4), SP.build("TO-220-3_Vertical")[0], "TO-220-3_Vertical") is None
    assert L.dip_read_clash(dip(n=2), SP.build("D_DO-41_SOD81_P10.16mm_Horizontal")[0], "D_DO-41") is None
    assert L.dip_read_clash(dip(), SP.build("SOIC-16_3.9x9.9mm_P1.27mm")[0], "SOIC-16") is None
    assert L.dip_read_clash({"package_type": "gullwing", "pin_count": 16}, SP.build("DIP-16_W7.62mm")[0], "DIP") is None
    assert L.dip_read_clash(None, SP.build("DIP-16_W7.62mm")[0], "DIP") is None
    assert L._dip_land(SP.build("DIP-16_W7.62mm")[0])[1] == 0.8 and L._dip_land(SP.build("SOT-23")[0]) is None
    assert D.dip_table(dip())
