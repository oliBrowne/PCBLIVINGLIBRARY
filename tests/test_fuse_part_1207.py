"""What counts as a plain two-terminal fuse (stdparts.fuse_part), for a fuse read from its datasheet: every designator
of the BOM line is an F AND the part search's own description calls the part a fuse, and nothing calls it one of the
things sold beside a fuse. The first try at this (2026-12-06) was taken out after review: its test also took fuse
HOLDERS and CLIPS (a clip is one terminal on joined pads; a holder can have more pads than two, and its land is the
holder's). So most of this file is what is NOT a fuse: a holder, clip, block, cover, cap, kit or accessory, however it
is spelt; another part with "fuse" in its name; a part with a third terminal; a part only the BOM calls a fuse.
The datasheet read is never asked.
Plain functions, no pytest needed: python3 -m tests.run_all test_fuse_part_1207"""
from ecadlib import stdparts as SP

FUSE, PKG = "FUSE BRD MNT 2A 125VAC/VDC 2SMD", "2-SMD, Square End Block"          # DigiKey's words for 0451002.MRL


def test_a_fuse_by_its_designator_and_the_part_search_s_description():
    assert SP.fuse_part("F4", FUSE, PKG)[0] == "Fuse"
    assert SP.fuse_part("F1, F2", "FUSE BOARD MOUNT 500MA 63VAC/VDC", "1206 (3216 Metric)")[0] == "Fuse"
    assert SP.fuse_part("F19", "Surface Mount Fuses OMF 125V 1.25A")[0] == "Fuse"                    # Mouser's words
    assert SP.fuse_part("F6", "PTC RESET FUSE 6V 500MA 1206", "1206 (3216 Metric)")[0] == "Polyfuse"
    assert SP.fuse_part("F7", "Resettable Fuses - PPTC 6V .5A")[0] == "Polyfuse"
    assert SP.fuse_part("F10", "FUSE BOARD MOUNT 500MA", mpn="MF-MSMF050-2")[0] == "Polyfuse"        # Bourns Multifuse


def test_a_holder_clip_block_cover_cap_kit_or_accessory_is_no_fuse():
    for said in ("FUSE HLDR CART 250V 10A PCB", "FUSE HOLDER BLADE 32V 30A PCB", "FUSEHOLDER 5X20MM PCB",
                 "Fuse Holder 5x20mm PC mount", "FUSE-HOLDER SMD 2410", "FUSE HLDRS CARTRIDGE",
                 "FUSE CLIP CARTRIDGE 250V 15A PCB", "Fuse Clips 5MM PC MOUNT", "FUSE CLIP BLADE 500V 30A PCB",
                 "FUSE BLOCK CART 250V 6.3A PCB", "FUSE BLOK CART 600V 30A CHASSIS", "TERM BLK FUSE 2POS",
                 "FUSE HOLDER COVER 5X20MM", "COVER FUSE HOLDER PCB 5X20MM", "FUSE COVER CLEAR", "FUSEHOLDER CAP 5X20MM",
                 "FUSE CAP SCREW TYPE", "FUSE KIT 0603 FAST 10 VALUES", "KIT FUSE SMD 1206", "FUSE ACCESSORY INSULATING BOOT",
                 "Fuse Holder Accessories 5x20 carrier", "FUSE CARRIER 5X20", "FUSE SOCKET PCB", "FUSE PULLER",
                 "FUSE BASE 2 POLE", "FUSE ADAPTER", "SPARE FUSE ASSORTMENT", "FUSE TAP ATO 10A", "FUSE BOX 6 WAY",
                 "FUSE PANEL 10POS", "FUSE HOUSING INLINE", "FUSE SHROUD 5X20", "FUSE CONTACT PCB 5MM", "FUSE TESTER",
                 "FUSE TOOL", "FUSE EXTRACTOR", "FUSE LABEL SET", "FUSE MARKER",
                 # ... written as one word with "fuse", beside a plain "fuse" that would pass for the part's kind
                 "FUSEHLDR FOR 5X20MM FUSE", "FUSECLIP 5MM FOR FUSE", "FUSEBLOCK 2 FUSE 30A", "FUSE HLD 5X20MM PCB",
                 "Fuseholders for 5x20 fuse", "FUSEHOLDER 5X20 FUSE INCLUDED 2A"):
        assert SP.fuse_part("F1", said, "")[0] is None, said
        assert SP.fuse_part("F1", said, "2-SMD")[0] is None, said
    # ... nor a part the BOM line itself calls one, whatever the part search says
    assert SP.fuse_part("F1", FUSE, PKG, ("Fuse holder 5x20", ""))[0] is None
    assert SP.fuse_part("F1", FUSE, PKG, ("", "fuse clip"))[0] is None
    # ... nor a part whose package is a holder's, a clip's or a cover's
    for pkg in ("Holder", "Fuse Clip", "Cartridge Holder, 2-SMD", "2-SMD, Cover", "Clip, 2 Pin"):
        assert SP.fuse_part("F1", FUSE, pkg)[0] is None, pkg


def test_a_fuse_sold_fitted_in_its_holder_counts_only_when_the_text_settles_it():
    # DigiKey's 0154002.DRT: the description is a fuse's (a rating, no holder), the package says the holder comes
    # with it and that the part has two SMD terminals
    assert SP.fuse_part("F5", FUSE, "2-SMD, Square End Block with Holder")[0] == "Fuse"
    assert SP.fuse_part("F5", "FUSE BRD MNT 2A 125VAC/VDC", "2-SMD, Square End Block with Holder")[0] == "Fuse"
    # not settled: no terminal count, another count, a holder only (nothing "with"), a holder in the description
    assert SP.fuse_part("F5", "FUSE BRD MNT 2A 125VAC/VDC", "Square End Block with Holder")[0] is None
    assert SP.fuse_part("F5", "FUSE BRD MNT 2A 125VAC/VDC", "4-SMD, Square End Block with Holder")[0] is None
    assert SP.fuse_part("F5", FUSE, "2-SMD, Holder")[0] is None
    assert SP.fuse_part("F5", FUSE, "2-SMD, Holder with Cover")[0] is None
    assert SP.fuse_part("F5", "FUSE HOLDER WITH FUSE 2A 2SMD", "2-SMD, Square End Block with Holder")[0] is None
    assert SP.fuse_part("F5", "FUSE WITH HOLDER 2A", "2-SMD")[0] is None


def test_the_designator_and_the_part_search_must_both_say_fuse():
    assert SP.fuse_part("D1", FUSE, PKG)[0] is None                    # a fuse's words on a diode's designator
    assert SP.fuse_part("U3", FUSE, PKG)[0] is None
    assert SP.fuse_part("F1, D2", FUSE, PKG)[0] is None                # one line, two kinds of designator
    assert SP.fuse_part("", FUSE, PKG)[0] is None
    assert SP.fuse_part("FB1", FUSE, PKG)[0] is None                   # a ferrite bead's designator
    assert SP.fuse_part("F1", "", PKG)[0] is None                      # no part search: the BOM's word alone
    assert SP.fuse_part("F1", "", PKG, ("Fuse 2A", "2A"))[0] is None
    assert SP.fuse_part("F1", None, None)[0] is None
    for said in ("DIODE SCHOTTKY 40V 3A DO214AB", "LED RED CLEAR 0603 SMD", "CAP TANT 100UF 16V 2917",
                 "CAP ALUM 100UF 20% 35V SMD", "TVS DIODE 5VWM 9.2VC SOD323", "VARISTOR 25V 120A 0805",
                 "GDT 90V 5000A 2 POLE SMD", "THERMISTOR PTC 470 OHM 20% 0603", "FERRITE BEAD 600 OHM 0603 1LN",
                 "FIXED IND 10UH 1.3A 120 MOHM SMD", "RES 10K OHM 1% 1/10W 0603", "CRYSTAL 16.0000MHZ 18PF SMD"):
        assert SP.fuse_part("F1", said, "2-SMD")[0] is None, said        # an F on the BOM is not enough


def test_a_part_with_fuse_in_its_name_only_is_no_fuse():
    for said in ("IC EFUSE 2.7-18V 10TDFN", "eFuse load switch 5V 2A", "IC ELECTRONIC FUSE 12V", "E-FUSE HOT SWAP CTRLR",
                 "IC PWR SWITCH N-CHAN 1:1 FUSE", "RES FUSIBLE 10 OHM 5% 1W", "FUSE RESISTOR 10 OHM", "TVS DIODE WITH FUSE",
                 "DIODE SCHOTTKY FUSE PROTECT", "LED FUSE INDICATOR", "CONN FUSED TERMINAL 2POS", "SWITCH FUSED ROCKER",
                 "THERMISTOR PTC FUSE 470 OHM", "VARISTOR WITH THERMAL FUSE 3 LEADS", "CAP FUSE TANT 100UF",
                 "FUSE BRD MNT 2A 3SMD", "FUSE BRD MNT 2A 125V 4-SMD", "FUSE 3 TERMINAL 30A", "FUSE BRD MNT 4 PIN",
                 "FUSE ARRAY 4 ELEMENT 1A 1206", "FUSE NETWORK 2A", "FUSE DUAL 2A 63V", "FUSE GMT 2A 125VAC INDICATING",
                 "FUSE ALARM 2A 125V", "FUSE SELF CTRL PROT 12A 36V SMD", "FUSE BATTERY PROTECTOR 12A", "FUSED INDUCTOR 10UH",
                 "FUSE W/HEATER 15A 36VDC"):
        assert SP.fuse_part("F1", said, "")[0] is None, said
    for pkg in ("3-SMD", "4-SMD, No Lead", "SOT-23-3", "4-DIP"):
        assert SP.fuse_part("F1", FUSE.replace(" 2SMD", ""), pkg)[0] is None, pkg
