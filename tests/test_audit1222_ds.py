"""What a datasheet read may release (the audit's last check, 22 December 2026): the reader's own doubts, a thermal pad
both reads missed, a sheet that only mentions the part, another package's pin table, pads the drawing does not print, and
the polarity mark of a land copied from a pad table. Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_ds"""
from ecadlib import crosscheck as CC, ds_route as DR
from tests.fixtures_lite import lite

# ------------------------------------------------------------------ the reader's own doubt (REL-6, DS4)
DOUBTS = {
    "part": ("The attached document is the XYZ501 datasheet; the requested part XYZ500 does not appear in it, so the XYZ501 pinout "
             "and package were used.", "This datasheet is for a different part (another series); no page names this part number.",
             "datasheet does not apply to this part", "the datasheet is for a different part number", "XYZ500 is not in the ordering table.",
             "Wrong document: this is an application note.", "The sheet covers another manufacturer's product.",
             "Datasheet is for XYZ501 instead of XYZ500.", "No datasheet for this part was attached; a similar one was used.",
             # (a stress test's own words, 12-23; the notes leave out the ordering letters of the number)
             "This PDF covers the XYZ501, not the XYZ500.", "I could not find XYZ500 in the ordering table.", "The attached file seems to be for a different regulator.",
             "Values were taken from the XYZ501 section since the XYZ500 has none.", "Only the 28-pin sibling is documented here.",
             "this drawing is for another package of the family; the numbers are my best guess"),
    "package": ("Two packages are offered; the ordering code cannot be matched to either, the VQFN drawing was used.",
                "It is unclear which package this part has.", "lead_span not readable, value from memory",
                "The suffix is ambiguous, went with the 24-lead one.", "Pinout copied from a similar chip in the same family.",
                "Land pattern belongs to the 20-pin version, extended to 24 pins.", "The pitch is unreadable; 0.65 is typical for this body.",
                # pins, but not their numbers alone: another part's, how many, how far apart, how thick, which is the +
                "The pinout was inferred from a similar one.", "The pinout was inferred from a similar device.", "Pin 1 taken from the XYZ501, assumed.",
                "The number of pins is assumed to be 2.", "Rows assumed 5 mm apart.", "Pin diameter assumed 1.2 mm.", "Pins assumed 3.5 apart.",
                "pin 1 to pin 2 distance guessed at 3.5", "Pin 1 is assumed to be the + (anode).",
                "Pin names 7-12 are hard to read and may be off by one.", "The pin table is cut off after pin 18; the rest follow the pattern.",
                "Pin numbering direction unclear, took counterclockwise.", "The pinout figure shows a bottom view, I mirrored it.",
                "I reconstructed the order of pins 1 to 4 from context.",
                # "terminal" and "lead" are the pads' words and the pins': only their sizes are the pads' (review 12-23)
                "Terminal functions were guessed.", "Lead functions assumed from the block diagram.", "Terminal names could not be read and were guessed.",
                "The leads are numbered by assumption.", "The lead numbers were guessed from a similar part.", "The terminals are assumed to be of the QFN-16 variant.",
                "Exposed pad assumed to be pin 9 (GND).", "Took the thermal pad size from a similar package.", "The wide body land was guessed.", "The terminals were guessed.",
                "I eyeballed the exposed pad.", "I picked the wide one because the part number says nothing.", "The thermal pad is assumed.", "No land pattern in the sheet; derived pads from lead dimensions."),
    "pads": ("The pad sizes are not readable in the drawing and were estimated from the terminal sizes.",
             "The land dimensions could not be read and were estimated from the body size.", "Pad width approximated from the figure's scale.",
             "Lead width assumed 0.4 mm.", "The exposed pad size was scaled from the drawing.", "I eyeballed the pads.",
             "Pad length is not printed, so I chose 1.6 mm.", "Pad sizes are placeholders."),
    "pins": ("Pin 1 position is assumed.", "No pin numbers are printed; numbering 1-2-3 assumed left to right.",
             "Pin 1 is not marked on the drawing; its position is assumed.", "Pins 1 to 8 are listed. They are taken counter-clockwise, assumed."),
    "any": ("my best guess", "value from memory", "not readable", "The dimension 5.8 may be 5.6; scan is poor.", "Dimensions are approximate.",
            "The RGE drawing is missing; I used the RHB drawing instead.", "Could be either RGE or RHB, picked RGE.", "The title reads XYZ501; treated as equivalent.",
            "Used JEDEC MO-153 values in place of the missing outline.", "The size may be off.", "Table and figure disagree; went with the table.")}
FINE = ("3D height not given", "pin 5 is not connected", "the tolerance is estimated by the maker at 5 %", "land pattern taken from page 12",
        "converted from inches", "dimensions for the 8-pin variant on page 14 were not used",
        "The SOIC outline on page 4 is a different package and was not used.", "Pin numbers are left out rather than guessed.",
        "Nothing was filled in from memory.", "The body height was estimated from the side view.", "Body outline assumed centred on the pads.",
        "Pin types inferred from the names.", "This part is not recommended for new designs.", "The part's weight is not listed.",
        "The arc cutout is approximated by rectangular pads.", "The datasheet covers this device and another device of the series.",
        "The part number is not printed on the package drawing.", "not applicable to this device",
        "The pins are listed on page 4. This body height is assumed.", "The drawing on page 9 was not used. It shows another package.",
        "Pad centres and lengths were derived from those edge dimensions.", "Pad centres computed from the 86.0 MIN outer span.",
        "Pin positions read from Figure 4 (bottom view), mirrored to top view.", "The name is derived from the body size and terminal count.",
        "Dimensions are left empty rather than taken from a generic SOIC-8.", "Pin 2 of the XYZ500 is the active-low RESET output.",
        "One large ground pad should be used in lieu of two separate pads.", "polarity must come from another source.",
        "Only the nominal values are given because no min or max is printed.", "Values are nominal, computed from min and max as printed.",
        "Through-hole outline (XYZ500, not the XYZ500A surface-mount variant) is on page 13.",
        "VREF may be 2.5 V.", "Pin 4 may be 3.3 V or 5 V.", "Bottom view; I rotated it to top view.", "Supply may be off when the input is high.",
        "I picked the DBV column because the part number ends in DBV.")


def test_a_sentence_that_doubts_the_part_its_package_pins_or_pads_is_told_from_a_harmless_note():
    for about, said in DOUBTS.items():
        for s in said:
            assert (DR.read_doubt(s, "XYZ500") or [None])[0] == about, (s, DR.read_doubt(s, "XYZ500"))
    assert [s for s in FINE if DR.read_doubt(s, "XYZ500")] == []
    # the sentence is quoted as it was written, and a long one is cut round the doubt
    assert DR.read_doubt("Page 3. The requested part XYZ500 does not appear in it.", "XYZ500")[1] == \
        "The requested part XYZ500 does not appear in it."
    long = "the numbers " + "of the table on page 3 " * 20 + "are my best guess"
    assert "best guess" in DR.read_doubt(long)[1] and len(DR.read_doubt(long)[1]) < 260


@lite
def test_a_doubt_of_the_first_or_the_second_read_holds_and_is_quoted(tmp_path):
    from tests import test_hold_matrix as HM
    for change, quote in (({"read": {"notes": ["The numbers are my best guess."]}}, 'first datasheet read says of itself: "The numbers are my'),
                          ({"second": {"package": {"unresolved": ["value from memory"]}}}, 'second datasheet read says of itself: "value from'),
                          ({"second": {"notes": ["This datasheet is for another part."]}}, 'second datasheet read says of itself: "This'),
                          ({"read": {"notes": ["Pin 5 is not connected."]}, "second": {"package": {"unresolved": ["3D height not given"]}}}, "")):
        item, said = HM.run(HM.merge(HM.QFN, change))
        holds = " | ".join(item.get("hold_reasons") or [])
        assert item["status"] == ("held" if quote else "ready") and quote in holds, (change, holds)


@lite
def test_doubted_pads_hold_only_the_pads_that_are_built(tmp_path):
    # the land is KiCad's, not the read's: what the read says of its own pads changes nothing on the board
    from tests import test_hold_matrix as HM
    guessed = {"read": {"notes": ["The pad sizes were estimated."]}}
    item, _ = HM.run(HM.merge(HM.SOIC, guessed))
    assert item["status"] == "ready" and item["source"]["footprint"].startswith("standard:"), item.get("hold_reasons")
    for note, quote in (("This datasheet is for a different part.",) * 2, ("Terminal functions were guessed.",) * 2,
                        ("The pad sizes were estimated. This datasheet is for a different part.", "for a different part"),
                        ("The pad sizes were estimated from the drawing of the QFN-16 variant.", "QFN-16 variant")):
        item, _ = HM.run(HM.merge(HM.SOIC, {"read": {"notes": [note]}}))
        assert item["status"] == "held" and quote in " | ".join(item["hold_reasons"]), (note, item.get("hold_reasons"))


def test_a_notes_part_number_may_leave_out_its_ordering_letters():
    about = lambda note, part: [a for a, _ in DR.read_doubts([note], [], part)]
    for part, said in (("TPS70345PWP", "TPS70345"), ("TPS70345PWP", "TPS70345PW"), ("MC74HC595ADR2G", "MC74HC595A"), ("SN65HVD230DR", "SN65HVD230"),
                       ("STM32F103C8T6", "STM32F103"), ("STM32F103C8T6", "STM32F103C8"), ("LM358-N", "LM358"), ("MCP6001RT-E/OT", "MCP6001R")):
        for note in (f"This sheet covers another one, not the {said}.", f"I could not find {said} in the ordering table.", f"{said} is not mentioned in this sheet."):
            assert about(note, part) == ["part"], (part, note)
    assert about("BC84 is not mentioned in this sheet.", "BC847") == [] and about("XYZ500 is not mentioned in this sheet.", None) == []


@lite
def test_a_shorter_number_may_be_another_part_and_clears_no_doubt(tmp_path):
    # the MCP6001R has its supply pins the other way round than the MCP6001: letters behind the figures can be a version (review 12-23)
    from tests import test_hold_matrix as HM
    for part, sister in (("MCP6001RT-E/OT", "MCP6001"), ("TL431A", "TL431"), ("LM2904B", "LM2904"), ("ULN2003V12", "ULN2003"), ("TPS2553DRV-1", "TPS2553")):
        for note in (f"The pinout is that of the {sister}.", f"This appears to be the datasheet of the {sister}."):
            assert [a for a, _ in DR.read_doubts([note], [], part)] == ["part"], (part, note)
        assert "package" in [a for a, _ in DR.read_doubts([f"Pin 1 taken from the {sister}, assumed."], [], part)], part
        assert DR.read_doubts([f"The pinout is that of the {part}."], [], part) == []
    own = {"bom": {"MPN": "XAM8002R", "Value": "XAM8002R"}, "pdf": HM.sheet("XAM8002R", HM.AMP, "D0008A")}
    for note, status in (("", "ready"), ("The pinout is that of the XAM8002.", "held"), ("VREF may be 2.5 V.", "ready"), ("Bottom view; I rotated it to top view.", "ready")):
        item, _ = HM.run(HM.merge(HM.SOIC, {**own, "read": {"notes": [note] if note else []}}))
        assert item["status"] == status, (note, item.get("hold_reasons"))


def test_a_name_with_two_counts_has_the_leads_of_the_first_and_the_body_of_the_second():
    # UCC256301: 14 leads in the 16 places of a 3.9 x 9.9 mm body; "SOIC-14-16" was read as the 14-lead body, 8.65 mm long, and the right
    # part held (stress test, 12-23)
    from ecadlib import librarian as L
    read = {"type": "gullwing", "pins": 14, "pitch": 1.27, "body": [3.9, 9.9]}
    fits = lambda text, **k: [L._read_fits(dict(read, **k), said) for _, said in L._packages_said(text, False, "ic")]
    assert fits("SOIC-14-16") == [True] and fits("SOIC-14-16", body=[3.9, 8.65]) == [False] and fits("SOIC-14") == [False]
    assert fits("SOIC-14", body=[3.9, 8.65]) == [True] and fits("SOIC-14-16", pins=16) == [False]
    assert fits("SOIC-14-150mil", body=[3.9, 8.65]) == [True] and fits("SOIC-14-1", body=[3.9, 8.65]) == [True]
    # the same line's Description says "SOIC-16": those are the places, when another of its cells gives both counts
    clash = lambda *cells, **k: L._read_clash(dict(read, **k), [(f"BOM {i}", c) for i, c in enumerate(cells)], {}, False, "ic")
    assert clash("SOIC-14-16", "LLC controller, SOIC-16") is None and clash("SOIC-16", "SOIC-14-16") is None
    assert "names a 16-pin SO outline" in clash("LLC controller, SOIC-16") and "16-pin" in clash("SOIC-14", "SOIC-16", body=[3.9, 8.65])
    assert "16-pin TSSOP" in clash("SOIC-14-16", "TSSOP-16") and clash("SOIC-14-16", "SOIC-16", body=[3.9, 8.65]) and clash("SOIC-14-16", "SOIC-16", pins=16)


def test_every_doubt_of_a_note_is_heard_not_only_the_first():
    # one note, two doubts: the mild one stood first and hid the grave one (review of this branch, 2026-12-23)
    mild = {"pins": "Pin numbers are assumed.", "pads": "Pad sizes were estimated."}
    grave = {"part": "The datasheet is for a different part.", "package": "It is unclear which package this part has.",
             "pads": "The hole sizes were estimated from the drawing."}
    for m, first in mild.items():
        for g, then in grave.items():
            for note in (f"{first} {then}", f"{then} {first}", f"{first[:-1]}; {then}"):
                said = DR.read_doubts([note], [], "XYZ500")
                assert {a for a, _ in said} == {m, g} and (g != "part" or said[0][0] == "part"), (note, said)
                assert said == DR.read_doubts([], [note], "XYZ500")
    one = "The pad sizes were estimated, the pin numbers assumed and the package could be SOT-23 or SOT-323."      # (... in one sentence)
    assert {a for a, _ in DR.read_doubts(one, [], "XYZ500")} == {"package"}, DR.read_doubts(one, [], "XYZ500")      # (pads and pins: no mild one)
    # said once, it is listed once: also where a sentence goes on about the one before
    for note in ("The pad sizes were estimated. They are 0.3 mm wide.", "Pin 1 is not marked. Its position is assumed.", "The pad sizes and the pad places are my best guess."):
        assert len(DR.read_doubts([note, note], [note], "XYZ500")) == 1, DR.read_doubts([note, note], [note], "XYZ500")


@lite
def test_only_a_doubt_about_the_numbers_of_the_pins_leaves_kicads_own_land_standing(tmp_path, monkeypatch):
    # Phoenix 1984617: "pin 1 ... not marked on drawing (assumed leftmost in top view)"; KiCad's land numbers its pads itself and the
    # block's symbol only counts its contacts. Main released it, this branch held it (998-part list, 2026-12-23)
    from ecadlib import datasheet as D
    from tests.test_tht_land_1207 import PIN1, RING, _adopt, block

    def put(note):
        said = DR.read_doubts([note], [], "1984617")
        assert said, note
        ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), review=[D.doubt_line("first", a, q) for a, q in said])
        assert ok == bool(run.fp), (note, st["tried"])
        return ok
    kept = (PIN1, "Pin 1 is not marked on the drawing. Its position is assumed.", "The numbers of the pins are assumed.",
            "no pin numbers are printed, numbering 1-2 assumed left to right")
    assert [n for n in kept if not put(n)] == []
    refused = ("This datasheet is for a different part.", "It is unclear which package this part has.", "my best guess",
               "The hole places were estimated from the drawing.",
               "Pin numbers are assumed. The datasheet is for a different part.", "Pin 1 position is assumed. The hole positions were assumed as well.",
               "Pin 1 position is assumed; the pitch was guessed.", "Pin numbers assumed: the drawing shows a different package variant.",
               "The pinout was inferred from a similar device's datasheet.", "The number of pins is assumed to be 2.", "Rows assumed 5 mm apart.",
               "Pin diameter assumed 1.2 mm.", "pin 1 to pin 2 distance guessed at 3.5", "Pin 1 assumed, as on the MKDS 1.5.", "Polarity assumed.",
               "Pin 1 to pin 2 assumed 5.", "Pin 1 is assumed 5 from the left end.", "All pins are assumed.", "The pin positions are assumed.",
               "The position of the pins is assumed.", "Pin 1 is marked. The position of pin 2 is assumed.")
    assert [n for n in refused if put(n)] == []


# ------------------------------------------------------------------ both reads miss the thermal pad (REL-10, DS2)
def no_pad(name):
    """The matrix's QFN, read twice without its thermal pad (no size, no pin), under this package name."""
    from tests import test_hold_matrix as HM
    pins = [p for p in HM.READ["pins"] if p["num"] != "17"]
    side = {"pins": pins, "package": {"exposed_pad": None, "land": None, "name": name}}
    return HM.merge(HM.QFN, {"read": side, "second": side, "pdf": [["XBK4316 data sheet"], ["Pin Functions", "NO. NAME TYPE DESCRIPTION", *(
        f"{p['num']} {p['name']} {'I' if p['type'] == 'input' else 'O'} The {p['name']} terminal" for p in pins)], ["Package outline RGT0016C"]]})


@lite
def test_a_thermal_pad_the_name_or_the_listing_gives_and_no_read_built_holds(tmp_path):
    from tests import test_hold_matrix as HM
    plain, silent = "VQFN-16_3x3mm_P0.5mm", {"src_package": "16-VFQFN"}
    for name, search, where in ((plain, {}, "the part search package names"), (plain + "_EP1.68x1.68mm", silent, "own package name names"),
                                ("VQFN-16-1EP_3x3mm_P0.5mm", {}, "own package name names"), (plain, silent, "")):
        item, _ = HM.run(HM.merge(no_pad(name), {"search": search}))
        holds = " | ".join(item.get("hold_reasons") or [])
        assert ("a thermal pad" in holds and where in holds) if where else "thermal pad" not in holds, (name, search, holds)
    # the other way round is no such clash: shops leave the words out (that listing proves no package either: held for that alone)
    item, _ = HM.run(HM.merge(HM.QFN, {"search": silent}))
    assert "thermal pad" not in str(item.get("hold_reasons"))


@lite
def test_the_standard_land_without_the_pad_is_held_alike(tmp_path):
    from tests import test_hold_matrix as HM
    for change, where in (({"search": {"src_package_device": "8-SOIC-EP"}}, "the part search package names a thermal pad"),
                          ({"read": {"package": {"name": "SOIC-8-1EP_3.9x4.9mm_P1.27mm"}}}, "own package name names a thermal pad"), ({}, "")):
        item, _ = HM.run(HM.merge(HM.SOIC, change))
        assert item["source"]["footprint"].startswith("standard:") and where in str(item.get("hold_reasons")), (change, item.get("hold_reasons"))
        assert item["status"] == ("held" if where else "ready")


def test_a_tab_or_a_drain_pad_counts_as_the_thermal_pad():
    from ecadlib import librarian as L
    row = lambda **k: dict({"src_package": "", "src_description": ""}, **k)
    said = lambda spec, r, ln=(): L.package_clash({"footprint": {"source": "datasheet:https://maker.example/a.pdf", "read": L.read_package(spec)}},
                                                  {"parameters": {}}, dict(ln), r, None) or ""
    dim = lambda v: {"nom": v}
    leads = {"name": "TO-263-5", "package_type": "gullwing", "pin_count": 5, "pitch": dim(1.7), "body_length": dim(10.16), "body_width": dim(9.0)}
    tab = row(src_package_said="TO-263-6, D2PAK (5 Leads + Tab), TO-263BA")
    assert "names a thermal pad" in said(leads, tab)
    assert "thermal pad" not in said(dict(leads, tab={"width": dim(10), "length": dim(9)}), tab)
    ends = [{"number": str(i + 1), "x": -2.8 if i < 4 else 2.8, "y": 0, "w": 0.8, "h": 0.6} for i in range(8)]
    drain = {"number": "5", "x": 0.6, "y": 0, "w": 4, "h": 4.4}
    fet = {"name": "PQFN-8", "package_type": "custom", "pin_count": 8, "pad_table": {"unit": "mm", "pads": ends + [drain]}}
    ep = row(src_package="8-PowerVDFN", src_package_device="8-DFN-EP (5x6)")
    assert "thermal pad" not in said(fet, ep)
    assert "8-DFN-EP" in said(dict(fet, pad_table={"unit": "mm", "pads": ends}), ep)
    assert "thermal pad" not in said(dict(fet, pad_table={"unit": "mm", "pads": ends + [dict(drain, w=0.9, h=0.9, role="thermal")]}), ep)
    # several makers list the number: not known to be this part's listing. A through-hole tab stands in the air
    assert "thermal pad" not in said(leads, dict(tab, src_several="ACME, OTHER"))
    held = [dict(p, type="thru_hole", drill=1.0) for p in ends]
    assert "thermal pad" not in said(dict(fet, pad_table={"unit": "mm", "pads": held}), row(src_package="8-SIP Exposed Tab, EP"))


# ------------------------------------------------------------------ a sheet that only mentions the part (REL-16)
def sheet_of(*lines, title="ZZ4400 low dropout regulator, OtherMaker"):
    """The first pages of a regulator's datasheet, these lines below its title."""
    return ["\n".join((title, "SOT-23-5", *lines, "Input voltage up to 6 V, output current 300 mA")), "Pin functions\n1 OUT\n2 GND\n3 EN\n4 NC\n5 IN",
            "Package outline SOT-23-5\nDimensions in mm"]


def test_a_sheet_that_only_compares_its_part_with_this_one_is_another_parts():
    from ecadlib import datasheet as D
    for said in (["Replaces XYZ99 in new designs (check the pinning)"], ["Similar parts: XYZ98, XYZ99, XYZ101"], ["NOT pin compatible with XYZ99"],
                 ["Similar parts:", "XYZ98", "XYZ99", "XYZ101"], ["Drop-in for XYZ99"], ["For lower noise see XYZ99."],
                 ["Cross reference", "XYZ99 ZZ4400", "XYZ77 ZZ4401"], ["Second source of the XYZ99", "The XYZ99 needs a larger capacitor than the ZZ4400."]):
        assert D.mentions_part(sheet_of(*said), "XYZ99") is False, said
    assert D.only_compared(sheet_of("Replaces XYZ99 in new designs"), "XYZ99") == \
        " as its own part: it is headed ZZ4400 and says 'Replaces XYZ99 in new designs'"


def test_a_family_sheet_that_prints_the_part_plainly_stays_its_datasheet():
    from ecadlib import datasheet as D
    for title, *said in (("XYZ99 low dropout regulator", "Replaces XYZ77", "Similar parts: ZZ4400, XYZ99"), ("ZZ4400/XYZ99 regulators", "ZZ4400 replaces XYZ99"),
                         ("XYZ9x regulators, see also ZZ4400", "For the 3.3 V version see XYZ99"), ("ZZ4400 family", "Ordering", "Part Package Reel", "XYZ99 SOT-23-5 3000"),
                         ("Low dropout regulator", "Replaces XYZ99")):
        assert D.mentions_part(sheet_of(*said, title=title), "XYZ99") is True, (title, said)
    # a wildcard in the title (Microchip's 'PIC18(L)F2X/4XK22') and a sister named there are the family
    assert D.mentions_part(sheet_of("Compared with PIC18F46K22 devices", title="PIC18(L)F2X/4XK22 data sheet"), "PIC18F46K22-I/PT") is True
    assert D.mentions_part(sheet_of("XYZ4401 and XYZ4402 are compatible", title="XYZ4401 regulator"), "XYZ4402") is True


@lite
def test_the_part_read_from_a_sheet_that_only_mentions_it_is_held(tmp_path):
    from tests import test_hold_matrix as HM
    other = [["ZZ4400 dual op amp", "OtherMaker", "Replaces XAM8002 in new designs"], *HM.SOIC["pdf"][1:]]
    item, _ = HM.run(HM.merge(HM.SOIC, {"pdf": other}))
    holds = " | ".join(item.get("hold_reasons") or [])
    assert item["status"] == "held" and "it is headed ZZ4400 and says 'Replaces XAM8002 in new designs'" in holds, holds


# ------------------------------------------------------------------ the pin table of another package (REL-3)
def table_says(title, pins, part, *package, tail="", first="XYZ3904 / XYZT3904 / XYZ321 / XYZ500\nSOT-23-5 (DBV) and SC-70-5 (DCK), TO-92 and SOT-23"):
    from tests.test_audit_pins_1222 import _page, _table
    from ecadlib import pin_sources as PS
    v = PS.check_pdf(_page(first, _table(title, pins) + tail), pins, pin_count=len(pins), blank=True, part=part, package=package)
    return "agreed" if v["status"] == "agreed" else v["why"]


def test_a_pin_table_headed_by_another_packages_code_or_as_reversed_confirms_nothing():
    from tests.test_audit_pins_1222 import SC70, SOT
    for title in ("DCK PACKAGE", "DCK PACKAGE (TOP VIEW)", "PACKAGE DCK", "Pin Functions: DCK Package", "DGN PACKAGE"):
        assert f"it is headed for another package ('{title}')" in table_says(title, SC70, "XYZ321DBV", "SOT-23-5"), title
    for title in ("Reverse pinout", "Pin Functions, reversed pinout (R version)", "Pin Functions: SOT-23-5, reverse pin-out"):
        assert "headed for a reversed pinout" in table_says(title, SC70, "XYZ321DBV", "SOT-23-5"), title
    # the code in the part's own number, or a code of its own body, is this part's table, whether its body is known here or not
    many = [(str(k), nm) for k, nm in enumerate("VIN SW GND EN FB SS PG BST".split(), 1)]
    for title, pins, part, package in (("DBV PACKAGE", SOT, "XYZ321DBV", "SOT-23-5"), ("DBV PACKAGE", SOT, "XYZ321", "SOT-23-5"),
                                       ("Pin Functions: DRV Package", many[:6], "TPS62240DRV", "WSON-6"), ("DRV PACKAGE", many[:6], "TPS62240DRVR", "WSON-6"),
                                       ("D PACKAGE (TOP VIEW)", many, "TPS54331DR", "SOIC-8"), ("POWER PACKAGE", SOT, "XYZ321DBV", "SOT-23-5")):
        assert table_says(title, pins, part, package) == "agreed", (title, part)


def test_a_page_that_names_another_package_and_never_this_one_confirms_nothing():
    to92, sot23 = [("1", "EMITTER"), ("2", "BASE"), ("3", "COLLECTOR")], ("SOT-23", "TO-236-3, SC-59, SOT-23-3")
    for tail in ("TO-92 bottom view", "Pin order of the TO-92 version seen from below", "Figure 2. TO-92, pin side view", "LP PACKAGE"):
        said = table_says("Pin configuration", to92, "XYZT3904", *sot23, tail="\n" + tail)
        assert f"its page names another package ('{tail}') and never this part's" in said, (tail, said)
    # the page names this part's package too, names none, or only a caption of something else does
    for tail in ("", "TO-92 and SOT-23 (top view)", "SOT-23", "TO-92 bottom view\nTO-236AB top view", "Figure 1. SO-8 thermal resistance"):
        assert table_says("Pin configuration", to92, "XYZT3904", *sot23, tail="\n" + tail) == "agreed", tail
    assert table_says("Pin configuration", to92, "XYZ3904", "TO-92_Inline", tail="\nTO-92 bottom view") == "agreed"
    assert table_says("Pin configuration", to92, "XYZT3904", tail="\nTO-92 bottom view") == "agreed"       # package not known
    # a footnote about a package with fewer leads than the table has pins names no other table (#502, there for drawings)
    many = [(str(k), nm) for k, nm in enumerate("VIN SW GND EN FB SS PG BST".split(), 1)]
    for note, agreed in (("DFN5", True), ("TSSOP8", False), ("DFN8", False)):
        said = table_says("Pin configuration", many, "XYZ54331", "SOIC-8", tail=f"\n1. Signal not connected in the {note} package.")
        assert (said == "agreed") == agreed, (note, said)


@lite
def test_the_hold_says_whose_pin_table_it_is(tmp_path):
    from tests import test_hold_matrix as HM
    first, (_, *table), last = HM.SOIC["pdf"]           # its pin table, headed for the TSSOP
    pages = [first, ["PW PACKAGE (TOP VIEW)", *table], last]
    item, _ = HM.run(HM.merge(HM.SOIC, {"pdf": pages}))
    holds = " | ".join(item.get("hold_reasons") or [])
    assert item["status"] == "held" and "headed for another package ('PW PACKAGE (TOP VIEW)'), not this part's" in holds, holds
    from ecadlib import messages as MS
    assert [MS.explain(r)["code"] for r in item["hold_reasons"]] == ["verify.datasheet_read", "datasheet.not_this_part"]


# ------------------------------------------------------------------ both reads with the same slip in the pads (DS1)
def twice(pad, **more):
    """The matrix's inductor, whose pads (length, width, distance of their centres) both reads give alike."""
    import json
    from tests import test_hold_matrix as HM
    pads = [{"number": n, "x": side * round(pad[2] / 2, 4), "y": 0, "w": pad[0], "h": pad[1]} for n, side in (("1", -1), ("2", 1))]
    table = json.dumps({"unit": "mm", "view": "top", "y_axis": "down", "origin": "center", "pads": pads})
    item, _ = HM.run(HM.merge(dict(HM.PRINTED, second={}), {"read": HM.two_pins("IHLP-1616BZ-11", (4.45, 4.06), pad),
                                                            "second": {"package": {"pad_table_json": table}}, **more}))
    return item["status"], " | ".join(item.get("hold_reasons") or [])


@lite
def test_a_slip_both_reads_share_is_held_by_the_land_drawings_numbers(tmp_path):
    for pad, said in (((1.8545, 1.6, 3.7845), "pad width 2.286 (the read: 1.6)"), ((1.930, 2.286, 3.709), "gap 1.930 (the read: 1.779)"),
                      ((1.8545, 2.386, 3.7845), "pad width 2.286 (the read: 2.386)")):
        status, holds = twice(pad)
        assert status == "held" and f"the land drawing dimensions another land than the read's: {said}" in holds, (pad, holds)
    assert twice((1.8545, 2.286, 3.7845)) == ("ready", "")              # as the drawing prints it
    assert twice((1.8545, 2.286, 7.569))[0] == "held"                   # a span that does not fit the body needs no drawing


def test_a_drawing_that_is_not_the_only_one_marks_the_land_but_does_not_hold_it():
    from ecadlib import land_text as LT, librarian as L
    pads, real = (3.0, 2.8, 6.5), LT.check_drawing
    off = {"why": None, "sizes": {"pad width": (3.75, "3.75"), "gap": (6.5, "6.5")}}
    assert real(off, pads)["contradicts"] and "pad width 3.75 (the read: 2.8)" in real(off, pads)["why"]
    line = "the land drawing dimensions another land than the read's: pad width 3.75 (the read: 2.8)"
    for record, got, held in (({"land_off": line}, ["footprint"], line), ({"contradicts": True}, ["footprint"], ""),
                              ({"land_off": line}, ["footprint (KiCad's land)", "symbol"], "")):      # the pads of another source
        assert L.land_drawing_off({"cross_check": {"checks": [record]}}, got) == held


# ------------------------------------------------------------------ the polarity mark of a land copied from a pad table (REL-7)
def led_land(*pads, polarized=True, kind="custom"):
    from ecadlib import footprint_gen as F
    table = {"unit": "mm", "view": "top", "y_axis": "down", "origin": "center", "pads": [
        dict(zip(("number", "x", "y", "w", "h"), p), **({"role": "mount"} if p[0] == "MP" else {})) for p in pads]}
    return F.build({"name": "LX2835", "package_type": kind, "body_length": 3.5, "body_width": 2.8, "height_max": 0.8, "pin_count": 2,
                    "polarized": polarized, "pad_table": table})[0]


UNEQUAL = (("1", -1.0, 0, 1.2, 2.0), ("2", 0.9, 0, 1.9, 2.0))


def test_a_polarized_land_from_a_pad_table_has_the_mark_of_the_other_lands():
    import re
    silk = lambda t: [tuple(float(v) for v in re.findall(r"-?[\d.]+", " ".join(re.findall(r"\((?:start|end) ([^)]*)\)", ln))))
                      for ln in t.splitlines() if '"F.SilkS"' in ln and "fp_line" in ln]
    t = led_land(*UNEQUAL)
    assert ' polarized ' in re.search(r'\(tags "([^"]*)"', t).group(1)
    assert silk(t) == [(-1.86, -1.51, -1.86, 1.51), (-1.86, -1.51, 1.86, -1.51), (-1.86, 1.51, 1.86, 1.51)]     # closed at pad 1's end
    upright = silk(led_land(("1", 0, -1.4, 2.0, 1.0), ("2", 0, 1.4, 2.0, 1.0)))
    assert upright[0] == (-1.51, -2.16, 1.51, -2.16) and {ln[1] for ln in upright[1:]} == {-2.16}, upright          # above pad 1
    for ln in silk(led_land(("1", -2.6, 0, 1.6, 3.2), ("2", 2.6, 0, 1.6, 3.2))):                                       # 0.2 mm off the pads
        assert ln[0] <= -3.66 or min(abs(ln[1]), abs(ln[3])) >= 1.86, ln
    mounts = (("MP", 0, 2.6, 1.5, 2.0), ("MP", 0, -2.6, 1.5, 2.0))                                                  # (a can's feet)
    can = led_land(*UNEQUAL, *mounts)
    assert " polarized " in can and len(silk(can)) == 5 and silk(can)[0] == (-1.86, -1.51, -1.86, 1.51), silk(can)
    assert not [ln for ln in silk(can) if ln[1] == ln[3] and min(ln[0], ln[2]) < 0.8 and max(ln[0], ln[2]) > -0.8], silk(can)
    foot = led_land(*UNEQUAL, ("MP", -2.0, 0, 0.6, 1.0))                                                            # one where the mark goes
    assert " polarized " not in foot
    plain = led_land(*UNEQUAL, polarized=False)                                                                      # as before
    assert "polarized" not in plain and len(silk(plain)) > 3 and "fp_poly" in [ln for ln in plain.splitlines() if "F.SilkS" in ln][-1]


def test_the_mark_releases_the_right_way_round_and_no_other():
    from ecadlib import footprint_rules as FR
    marked, plain = led_land(*UNEQUAL), led_land(*UNEQUAL, polarized=False)

    def errors(land, one, two, device):
        return " | ".join(m for level, _, m in FR.check(land, symbol_pins={"1": one, "2": two}, device=device, source={
            "symbol": "datasheet:u", "footprint": "datasheet:u"}) if level == "error")
    for one, two, device in (("Cathode", "Anode", "diode"), ("K", "A", None), ("-", "+", "diode"), ("+", "-", "capacitor"), ("LED K", "LED A", "diode")):
        assert errors(marked, one, two, device) == "", (one, two, device)
        assert FR.UNMARKED in errors(plain, one, two, device), (one, two, device)
    for one, two, device in (("Anode", "Cathode", "diode"), ("A", "K", None), ("+", "-", "diode"), ("-", "+", "capacitor"), ("LED A", "LED K", "diode")):
        assert "placed backwards" in errors(marked, one, two, device), (one, two, device)
    # + and - on a part nothing calls a diode or a capacitor, and a capacitor's P and N, do not say what the mark means
    for one, two, device in (("+", "-", None), ("-", "+", None), ("N", "P", "capacitor"), ("P", "N", None)):
        assert FR.UNMARKED in errors(marked, one, two, device), (one, two, device)
    battery = led_land(*UNEQUAL, kind="connector")                                    # a battery holder's + and - as well
    assert " polarized " in battery and FR.UNMARKED in errors(battery, "+", "-", None)


@lite
def test_a_right_led_on_a_pad_table_land_is_ready_and_a_reversed_one_held(tmp_path):
    import json
    from ecadlib import datasheet as D
    from tests import test_datasheet as TD, test_hold_matrix as HM
    form = D.output_schema()["properties"]["package"]["properties"]["pad_table"]["anyOf"][0]["properties"]
    pad = next(o["items"]["properties"] for o in form["pads"].get("anyOf", [form["pads"]]) if "items" in o)
    pads = [{"number": n, "x": x, "y": 0, "w": w, "h": h} for n, x, _, w, h in UNEQUAL]
    table = {"unit": "mm", "view": "top", "y_axis": "down", "origin": "center", "pads": pads}
    asked = {**dict.fromkeys(form), **table, "arrays": [], "keepouts": [],            # every field the reader's form asks for
             "pads": [{**dict.fromkeys(pad), **p} for p in pads]}

    def led(one, two):
        names = [TD.pin("1", one, "passive"), TD.pin("2", two, "passive", "right")]
        read = HM.merge(HM.two_pins("LED 2835", (3.5, 2.8), (1.2, 2.0, 2.0)), {"pins": names, "package": {
            "package_type": "custom", "polarized": True, "land": None, "pad_table": asked}})
        item, _ = HM.run({"bom": {"Designator": "D1", "Value": "White", "MPN": "LX2835W", "Manufacturer": "ACME", "Datasheet": HM.URL,
                                  "Description": "LED white 2835 SMD"}, "sources": ["datasheet"], "read": read,
                          "second": {"package": {"pad_table": None, "pad_table_json": json.dumps(table)}},
                          "search": {"src_package": "2-SMD, No Lead", "src_description": "LED WHITE 2835", "src_manufacturer": "ACME"},
                          "look": HM.drawn_sizes("lands", 2, pad_size=[p[3:] for p in UNEQUAL], centres=(1.9, None)),
                          "pdf": [["LX2835W white LED data sheet"], ["Pin Functions", "PIN NAME", f"1 {one}", f"2 {two}"]]})
        return item["status"], " | ".join(item.get("hold_reasons") or [])
    status, holds = led("Cathode", "Anode")
    assert status == "ready", holds
    status, holds = led("Anode", "Cathode")
    assert status == "held" and "placed backwards" in holds, holds


@lite
def test_a_part_number_two_kicad_lands_carry_does_not_choose_one_of_them(tmp_path):
    from tests import test_hold_matrix as HM, test_librarian as TL
    EIGHT, short, wide = [str(i) for i in range(1, 9)], (1.55, 0.6, 5.4), (1.1, 0.6, 5.8)
    lands = lambda **named: {k: v for name, pads in named.items() for k, v in HM.kicad_land(f"Converter_Test:{name}", pads, **HM.SO8).items()}

    def part(mpn, **named):
        item, _ = HM.run({"bom": {"Value": mpn, "MPN": mpn, "Manufacturer": "ACME", "Description": "Test converter"}, "sources": ["kicad"],
                          "kicad": {f"Regulator_Test:{mpn}": TL.ksym(mpn, EIGHT)}, "lands": lands(**named)})
        lines = item["librarian"]["tried"] + (item.get("hold_reasons") or [])
        return item["status"], " | ".join(lines)
    status, lines = part("XCN5021", ACME_XCN5021=short, ACME_XCN5021_Horizontal=wide)
    assert status == "held" and "ACME_XCN5021 " in lines and "ACME_XCN5021_Horizontal" in lines and "no look needed" not in lines, lines
    for others in ({}, {"ACME_XCN5021_Vertical": short}, {"ACME_XCN5021_HandSoldering": wide}, {"ACME_XCN5021_CircularHoles": wide},
                   {"ACME_XCN5021_Longpads": wide}, {"ACME_XCN50217_Horizontal": wide}):          # alone, the same pads, KiCad's variants, a longer number
        status, lines = part("XCN5021", ACME_XCN5021=short, **others)
        assert "no look needed" in lines and "that number too" not in lines, (others, lines)


# ------------------------------------------------------------------ the fourth look (2026-12-22): right parts these rules held
def test_a_family_titled_by_a_range_stays_its_parts_sheet_when_its_ends_have_other_digit_counts():
    from ecadlib import datasheet as D
    features = ["Schottky rectifier", "Features", "Low forward voltage", "Low profile package", "Mechanical data", "Case: molded plastic"]
    for title, part, columns in (("SS32 THRU SS320", "SS34", "SS32 SS33 SS34 SS35 SS36 SS310 SS320"), ("MB2S - MB10S", "MB6S", "MB2S MB4S MB6S MB8S MB10S"),
                                 ("SB520 THRU SB5100", "SB560", "SB520 SB530 SB540 SB560 SB5100")):
        assert D.mentions_part(sheet_of(*features, "Type number " + columns + " Unit", title=title), part) is True, title
        assert D.mentions_part(sheet_of(*features, "Similar parts: " + columns, title="ZZ4400 regulator"), part) is False, part
    # onsemi's sheet of the SS34 (SS39/D): its document number is another part's, its table and its ordering list print the part
    onsemi = ["SS39/D", "Schottky Rectifier", "SS32 - S310", *features, "Units SS32 SS33 SS34 SS35 SS36 SS38 SS39 S310", "SS32", "SS33", "SS34"]
    assert D.mentions_part(sheet_of(*onsemi, title="DATA SHEET"), "SS34") is True


def test_a_clones_sheet_with_the_same_digits_is_another_parts():
    from ecadlib import datasheet as D
    for title in ("ZZ8002 dual op amp", "ZZ8002B dual op amp"):
        for said in ("Replaces XAM8002 in new designs", "NOT pin compatible with XAM8002"):
            assert D.mentions_part(sheet_of(said, title=title), "XAM8002") is False, (title, said)
    for title, part in (("MC74HC595A shift register", "74HC595D"), ("PIC12(L)F1571/2 microcontrollers", "PIC12F1572-I/SN")):     # one family
        assert D.mentions_part(sheet_of(f"See also {part[:9]}", title=title), part) is not False, title


@lite
def test_a_caption_with_nxps_outline_number_alone_names_its_package(tmp_path):
    from tests import test_hold_matrix as HM
    first, table, last = HM.SOIC["pdf"]
    for caption, status in (("Fig 2. Pin configuration SOT96-1", "ready"), ("Fig 2. Pin configuration SOT96-1 and SOT505-1", "ready"),
                            ("Fig 2. Pin configuration SOT505-1", "held")):
        item, _ = HM.run(HM.merge(HM.SOIC, {"pdf": [first, [*table, caption], last]}))
        assert item["status"] == status, (caption, item.get("hold_reasons"))


def test_a_running_header_that_lists_its_parts_in_short_names_each_of_them():
    from ecadlib import datasheet as D
    sheet = lambda head: [f"{head}\npage {i}" for i in range(5)]
    for head, part in (("ATtiny1614/1616/1617", "ATTINY1616-SNR"), ("MCP73831/2", "MCP73832T-2ACI/OT"), ("MCP3004/3008", "MCP3008-I/SL"),
                       ("PIC16F882/883/884/886/887", "PIC16F887-I/PT")):
        assert D.sibling_sheet(sheet(head), part) is None, head
    assert "names MCP3004, not MCP3204" in D.sibling_sheet(sheet("MCP3004/3008"), "MCP3204-CI/SL")
    assert "names ATTINY1614" in D.sibling_sheet(sheet("ATtiny1614/1616"), "ATTINY1617-MNR")


def test_a_doubt_said_in_other_words_is_a_doubt():
    from ecadlib import ds_route as DR
    for note in ("I could not find XYZ500 in this document.", "XYZ500 is missing from this datasheet.", "There is no mention of XYZ500 in the datasheet.",
                 "This appears to be the datasheet of the XYZ501.", "The PDF is the ZZ7700 datasheet, not XYZ500.", "Used the XYZ501 pinout as XYZ500 is absent.",
                 "The pinout is that of the XYZ501, the nearest part.", "The package may be SOIC-8 or MSOP-8; SOIC-8 was chosen.", "The pinout may be mirrored.",
                 "Pad sizes are typical IPC values, not from the datasheet.", "The land pattern is borrowed from the TSSOP-8."):
        assert DR.read_doubt(note, "XYZ500"), note
    for note in ("The exposed pad may be left open or tied to GND.", "Datasheet note: chamfer may be on pin 1 or pin 4 depending on raw materials.", "This appears to be the datasheet of the XYZ500.", "The pinout is that of the XYZ500."):
        assert DR.read_doubt(note, "XYZ500") is None, note


def test_a_number_listed_only_with_its_lead_free_letter_and_a_symbols_layout_are_no_doubt():
    from ecadlib import ds_route as DR
    for part, note in (("AD5274BRM", "AD5274BRM without the Z is not listed, RM = MSOP is taken from those rows."),
                       ("XYZ500-7", "XYZ500-7 is not listed separately; -7 is the reel size."),
                       ("LTM4671", "Pin table lists no types; electrical types and sides are inferred from the pin names.")):
        assert DR.read_doubt(note, part) is None, note
    for note in ("XYZ500-7 is not listed.", "The pins are inferred from the picture.", "The part number is not listed in this datasheet."):
        assert DR.read_doubt(note, "XYZ500-7"), note


@lite
def test_words_that_say_the_part_has_no_thermal_pad_do_not_hold_it_and_an_esop_does(tmp_path):
    from tests import test_hold_matrix as HM
    for change, status in (({"bom": {"Footprint": "SOIC-8 without exposed pad"}}, "ready"), ({"bom": {"Footprint": "SOIC-8 (no EP)"}}, "ready"),
                           ({"read": {"package": {"name": "SOIC-8 (D0008A), no thermal pad"}}}, "ready"), ({"bom": {"Footprint": "SOP-8-EP"}}, "held"),
                           ({"bom": {"Footprint": "ESOP-8"}}, "held"), ({"bom": {"Footprint": "HSOP-8"}}, "held"),
                           ({"bom": {"Footprint": "", "Description": "Buck converter 3A SOIC-8 with exposed pad"}}, "held"),
                           ({"bom": {"Footprint": "", "Description": "Op amp dual SOIC-8, no thermal pad"}}, "ready")):
        item, _ = HM.run(HM.merge(HM.SOIC, change))
        assert item["status"] == status, (change, item.get("hold_reasons"))


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1222_ds"]))
