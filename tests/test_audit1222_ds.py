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
             "this drawing is for another package of the family; the numbers are my best guess"),
    "package": ("Two packages are offered; the ordering code cannot be matched to either, the VQFN drawing was used.",
                "It is unclear which package this part has."),
    "pads": ("The pad sizes are not readable in the drawing and were estimated from the terminal sizes.",
             "The land dimensions could not be read and were estimated from the body size.", "lead_span not readable, value from memory",
             "Lead width assumed 0.4 mm.", "The exposed pad size was scaled from the drawing."),
    "pins": ("Pin 1 position is assumed.", "The pinout was inferred from a similar one."),
    "any": ("my best guess", "value from memory", "not readable")}
FINE = ("3D height not given", "pin 5 is not connected", "the tolerance is estimated by the maker at 5 %", "land pattern taken from page 12",
        "converted from inches", "dimensions for the 8-pin variant on page 14 were not used",
        "The SOIC outline on page 4 is a different package and was not used.", "Pin numbers are left out rather than guessed.",
        "Nothing was filled in from memory.", "The body height was estimated from the side view.", "Body outline assumed centred on the pads.",
        "Pin types inferred from the names.", "This part is not recommended for new designs.", "The part's weight is not listed.",
        "The arc cutout is approximated by rectangular pads.", "The datasheet covers this device and another device of the series.",
        "The part number is not printed on the package drawing.", "not applicable to this device")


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
    item, _ = HM.run(HM.merge(HM.SOIC, {"read": {"notes": ["This datasheet is for a different part."]}}))
    assert item["status"] == "held"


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


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1222_ds"]))
