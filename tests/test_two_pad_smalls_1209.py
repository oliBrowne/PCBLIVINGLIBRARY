"""Review 2026-12-07 of the fuse / two-pad stream (review1_twopad.md), its small follow-ups:
- an unresolved entry that joins a second unknown to "pads not numbered" is kept (numbering_note);
- a read that marks a polarity in other words ("pin-1", "first pin", "Pad K", "+ve", "IN / OUT", pad labels A1 / K1 /
  IN / OUT / VIN / GND) is not given the unnumbered two-pad treatment (POLARITY_SAID / POLARITY_LABEL);
- a numbering key names the part only by a code printed where the sample's code stands on a line of the same shape
  (numbering_key);
- a fuse land built from its datasheet is still compared with the size or the leaded mount its part number encodes
  (release_check.chip_size_problem, librarian.chip_size_clash);
- a thermal, glass, cartridge, blade or leaded fuse is not called a plain two-terminal fuse (stdparts.fuse_part);
- the no-API-key read of a saved answer gets the same fuse word as the keyed one (librarian.src_datasheet).
Plain functions, no pytest needed: python3 -m tests.run_all test_two_pad_smalls_1209"""
from ecadlib import datasheet as D, ds_route as DR
from tests.fixtures_lite import lite
from tests.test_two_pad_numbering_1207 import URL, _chip, _numbers, _pad, _table


# ================================================================= numbering_note: one entry, two unknowns

JOINED = ("land pattern not drawn, pads not numbered", "pad layout not given; pads not numbered",
          "terminal not drawn; pad numbering not shown", "pad pattern not defined, pads not numbered",
          "no land pattern in the datasheet; pads not numbered", "land not printed; numbering not printed",
          "pads not numbered nor land drawn", "land pattern not drawn & pads not numbered",
          "land pattern not drawn / pads not numbered", "land pattern not drawn - pads not numbered",
          "land pattern not drawn – pads not numbered", "land pattern not drawn: pads not numbered",
          "pad numbering: terminal not drawn", "pad numbering (land pattern not drawn)", "pads not numbered. land not drawn",
          "pads not numbered + layout not given", "pads not numbered, not drawn", "pad numbering (not printed",
          "pad numbering (drawing not given)", "pads neither numbered nor drawn")


def test_an_entry_that_joins_a_second_unknown_to_the_numbering_is_kept_and_holds():
    for u in JOINED:
        assert not D.numbering_note(u), u
        res = D.process(_table(unresolved=[u]), "0154002.DRT", URL, two_pad="Fuse")
        assert u in (res["spec"].get("unresolved") or []), (u, res["spec"].get("unresolved"))
        assert DR.hold_reasons(res), u


def test_an_entry_only_about_the_numbering_is_still_settled():
    # every such entry in the 944 saved reads (review t2e_realnotes), and the same said other ways
    for u in ("pad numbering (pads not numbered on the drawing)", "pin numbering (not printed)", "pad numbers",
              "pad numbers (not printed)", "pin numbers not shown", "pad numbering (not drawn)", "numbering",
              "pad numbering (not shown on the drawing)", "pad numbering not shown; pads not numbered",
              "neither pad is numbered", "pads are unnumbered", "Pad numbering (none given)"):
        assert D.numbering_note(u), u
    res = D.process(_table(unresolved=["pin numbering (not printed)", "pad numbers not shown; pads not numbered"]),
                    "0154002.DRT", URL, two_pad="Fuse")
    assert _numbers(res["spec"]) == ["1", "2"] and not res["spec"].get("unresolved"), res["spec"].get("unresolved")
    for u in ("", None, "   ", "()", ";", "pad 1 numbering", "pads"):
        assert not D.numbering_note(u), u


# review 2026-12-09 (review2_smalls item 3): the same with no mark between the two, joined by a line break, said in one
# clause, or a count of the pads rather than their numbering
JOINED_UNMARKED = ("land pattern not drawn pads not numbered", "pad layout not given pads not numbered",
                   "terminal not drawn pad numbering not shown", "no land pattern in the datasheet pads not numbered",
                   "land not printed numbering not printed", "land pattern not drawn\npads not numbered",
                   "land pattern not drawn\tpads not numbered", "pads not numbered\nnot drawn",
                   "pad numbering not shown land pattern not drawn", "land pattern not drawn-pads not numbered",
                   "pad layout not given' pads not numbered", "the unnumbered pads are not drawn in the datasheet",
                   "land pattern not given for the unnumbered pads", "land pattern of the unnumbered pads not shown",
                   "no land pattern drawn for these unnumbered pads", "pads not drawn not numbered",
                   "pad layout not defined in the datasheet for the numbered pads", "terminal not drawn pad numbering",
                   "drawing of the land not given numbering not shown", "pads not drawn pad numbering",
                   "pad numbering not shown\xa0land pattern not drawn", "number of pads not given",
                   "number of terminals not stated in the datasheet", "number of lands not defined",
                   "the number of pins is not given")


def test_an_entry_that_joins_a_second_unknown_with_no_mark_between_them_is_kept_and_holds():
    for u in JOINED_UNMARKED:
        assert not D.numbering_note(u), u
        res = D.process(_table(unresolved=[u]), "0154002.DRT", URL, two_pad="Fuse")
        assert u in (res["spec"].get("unresolved") or []), (u, res["spec"].get("unresolved"))
        # (the release check holds on both: an entry that names no pad is held as an open one, librarian)
        assert DR.hold_reasons(res) or DR.open_unresolved(res["spec"]), u
    for u in ("pad numbers (none given, not drawn)", "pads are not numbered in the datasheet", "lands not numbered",
              "no pad numbering given", "pins not numbered on the drawing"):
        assert D.numbering_note(u), u


# ================================================================= POLARITY_SAID / POLARITY_LABEL: other words for a polarity

POLAR_NOTES = ("pin-1 is the left pad", "the first pin is on the left", "Pad K on the left", "Pad A on the right",
               "terminal A to the left", "pads A and K", "+ve side on the left", "-ve side on the right", "IN / OUT",
               "line side and load side", "1 = input, 2 = output", "input side on the left", "the marked end is the input",
               "marking side up, on the left", "the white line marks the input", "current direction arrow on the top",
               "Side 1 is the left pad", "pin_1 at the left", "pad #1 at the left", "K / A terminals", "terminal (K)",
               "pad K1 on the left", "direction of the current is shown by the arrow")
POLAR_LABELS = ("A1", "K1", "IN", "OUT", "VIN", "V_OUT", "GND", "LINE", "LOAD", "+V", "V+", "P1", "pad A1", "(K)", "pin-K")


def test_a_read_that_names_its_terminals_or_marks_a_polarity_in_other_words_is_not_numbered():
    for note in POLAR_NOTES:
        res = D.process(_table(notes=[note]), "X", URL, two_pad="Fuse")
        assert _numbers(res["spec"]) == [None, None], note
        assert D.polarity_marks(res["spec"], res["sidecar"]["extraction"]), note
    for lab in POLAR_LABELS:
        res = D.process(_table(pads=[_pad(-3.19, label=lab), _pad(3.19, label="right pad")]), "X", URL, two_pad="Fuse")
        assert _numbers(res["spec"]) == [None, None], lab
        assert D.polarity_marks(res["spec"], res["sidecar"]["extraction"]), lab
    ext = _table()
    ext["symbol_description"] = "SMD fuse, terminals K / A"
    res = D.process(ext, "X", URL, two_pad="Fuse")
    assert _numbers(res["spec"]) == [None, None]


def test_words_that_name_no_terminal_still_mark_no_polarity():
    for note in ("Recommended pad layout (page 4): pad 1.96 (along the length) x 3.15, gap 2.95, overall 6.86.",
                 "height_max taken from the end-view 2.69 +/- .25 dimension (square end cap).", "non-polarized fuse",
                 "no polarity", "Terminals are not numbered in the datasheet, so the pin list is empty.", "Side view",
                 "lead-free terminations", "input protection fuse for the 5 V rail", "Marking: ampere rating code",
                 "pad pitch 4.9 mm", "end caps of tin-plated brass", "A pad 4.24 x 3.81 at each end", "pads 1.96 x 3.15",
                 "the end Cap is 1.2 mm long", "N/A", "Rated 2 A, 125 V", "pad 1.5 x 2 mm", "fuse in its holder"):
        res = D.process(_table(notes=[note]), "X", URL, two_pad="Fuse")
        assert D.polarity_marks(res["spec"], res["sidecar"]["extraction"]) == [], \
            (note, D.polarity_marks(res["spec"], res["sidecar"]["extraction"]))
        assert _numbers(res["spec"]) == ["1", "2"], note
    for lab in ("4.24 x 3.81 pad (left)", "left pad", "right", "terminal", "pad", "", None, "B2", "2A"):
        res = D.process(_table(pads=[_pad(-3.19, label=lab), _pad(3.19)]), "X", URL, two_pad="Fuse")
        assert _numbers(res["spec"]) == ["1", "2"], lab


# ================================================================= numbering_key: the code as an entry of the list of codes

def _key_pages(*lines, key="0451 001. M R L"):
    from tests.test_numbering_key_1207 import HEAD
    return [HEAD + "\n".join(lines) + "\n", "Part Numbering System\n" + key + "\nSeries Amp Code Quantity Packaging\n"]


def test_a_numbering_key_names_the_part_by_a_code_in_the_column_of_codes():
    # the real 451 sheet's text layer (Littelfuse, 2025): the 1 A row comes out broken ("1. 0 0 0 01. 125 ..."), so the
    # sample's own code 001. is printed nowhere but in the key; the 2 A code stands where the other rows' codes stand
    real = ("1. 0 0 0 01. 125 0.0780 0.6029 - x x x x x x", "1 .50 01. 5 125 0.0630 0.853 - x x x - x x", "2.00 002. 125",
            "50A @125VAC/VDC", "2.50 02.5 125 0.0286 1 .029 - x x x x x x", "3.00 003. 125 0.0227 1 .650 - x x x - x x",
            "4.00 004. 125 0.0160 3.152 - x x x x x x", "10.0 010. 125")
    pages = _key_pages(*real)
    assert D.numbering_key(pages, "0451002.MRL") == ("0451 001. M R L", "002.")
    assert D.mentions_part(pages, "0451002.MRL") is True
    assert D.numbering_key(pages, "0451004.MRL") == ("0451 001. M R L", "004.")
    assert D.numbering_key(_key_pages("1.00 001. 125", "2.00 002. 125"), "0451002.MRL") == ("0451 001. M R L", "002.")
    # codes in the first column, the reel codes of a tantalum's key
    assert D.numbering_key(_key_pages("002. 2.00 125", "003. 3.00 125"), "0451002.MRL") is not None
    assert D.numbering_key(["ORDERING INFORMATION\n293D 107 X9 010 D 2WE3\n2TE3 : 7 in reel\n2WE3 : 13 in reel\n"],
                           "293D107X9010D2TE3") == ("293D 107 X9 010 D 2WE3", "2TE3")


def test_a_code_printed_only_as_a_word_elsewhere_never_names_the_part():
    cases = [
        (_key_pages("1.00 001. 125", "Rated up to 125."), "0451125.MRL"),                   # a sentence's end
        (_key_pages("2.00 002. 125"), "0451002.MRL"),                                       # one row: no column
        (_key_pages("1.00 001. 125", "Amp code 002. on request"), "0451002.MRL"),          # another line's shape
        (_key_pages("1.00 001. 125", "2.00 x 002. 125"), "0451002.MRL"),                    # another place in the row
        (_key_pages("1.00 001. 125", "0453 002. M R L"), "0451002.MRL"),                    # another series' key
        (_key_pages("2.00 002. 125", "2.00 002. 125"), "0451002.MRL"),                      # the same row twice
        (_key_pages("Tolerance +/- 0.4", "0.5 pitch", key="ABC1 C - 30 DS - 0.5 V"), "ABC1C-30DS-0.4V"),   # a dimension
        (_key_pages("2.0X1.2 3.2X1.6", key="ABCD12 3.2X1.6 - 100 T"), "ABCD122.0X1.2-100T"),  # sizes on one line
        (_key_pages("S12 S16 S20", key="ABCD12 S16 - 100 T"), "ABCD12S12-100T"),
        (_key_pages("S2R G2H", key="ABCD1 S2R - TB"), "ABCD1G2H-TB"),
        (_key_pages("stack heights (3.0) (3.5) (4.0)", key="DF40 HC (3.0) - 30 DS - 0.4 V (51)"), "DF40HC(4.0)-30DS-0.4V(51)"),
        (_key_pages("12.000MHZ 16.000MHZ", key="ABM8 - 12.000MHZ - B2 - T"), "ABM8-16.000MHZ-B2-T"),
        (_key_pages("1R0 2R5 6R3", key="1206 X 103 K 2R5"), "1206X103K6R3"),
    ]
    for pages, mpn in cases:
        assert D.numbering_key(pages, mpn) is None, (mpn, pages[0][-80:])
    assert D.numbering_key([], "0451002.MRL") is None and D.numbering_key([None, ""], "0451002.MRL") is None


def test_a_plain_number_in_a_column_of_a_dimension_table_never_names_the_part():
    # review 2026-12-09 (review2_smalls item 4): a dimension table's rows are of one shape, so the 0.4 mm pitch part
    # was named on its 0.5 mm sibling's sheet; a sentence's end is no code either
    key = "ABC1 C - 30 DS - 0.5 V"
    for lines in (("Symbol Min Nom Max", "A 0.4 0.5 0.6", "B 0.2 0.3 0.4", "Pitch 0.5 mm"),
                  ("Recommended land pattern", "Pad width 0.4", "Pad pitch 0.5", "Pad length 1.2"),
                  ("b 0.4", "e 0.5"), ("0.4", "1.2", "30")):
        assert D.numbering_key(_key_pages(*lines, key=key), "ABC1C-30DS-0.4V") is None, lines
    for lines in (("Rated up to 125.", "Rated up to 250."), ("125. The fuse is tested", "260. Peak reflow")):
        assert D.numbering_key(_key_pages(*lines), "0451125.MRL") is None, lines
    assert D.numbering_key(_key_pages("0.20 0.40 15 100", "0.50 1.00 15 100", key="PTC12 L 0.20 YR"), "PTC12L0.50YR") is None
    # a code padded with zeros, or in brackets, is still a code of the list
    assert D.numbering_key(_key_pages("1.00 001. 125", "2.00 002. 125"), "0451002.MRL") == ("0451 001. M R L", "002.")
    assert D.numbering_key(_key_pages("004. 4.00 125", "010. 10.0 125"), "0451010.MRL") == ("0451 001. M R L", "010.")
    assert D.numbering_key(_key_pages("(3.0) 3.0 mm", "(4.0) 4.0 mm", key="DF12 (3.0) - 30 DP - 0.5 V (86)"),
                           "DF12(4.0)-30DP-0.5V(86)") == ("DF12 (3.0) - 30 DP - 0.5 V (86)", "(4.0)")


def test_a_code_on_thousands_of_lines_is_searched_in_one_pass():
    # review 2026-12-09 (review2_smalls item 5): each line holding the code was compared with every other line, so a
    # code on 6000 lines with no other code beside it took seconds, and a minute with the key on every 10th line
    import time
    key = "0451 001. M R L"
    for text, want in (("\n".join([key] + ["X 002."] * 6000), None),
                       ("\n".join(([key] + ["X 002."] * 9) * 600), None),
                       ("\n".join([key] * 3000 + ["X 002."] * 3000), None),
                       ("\n".join([key] + ["X 002."] * 6000 + ["X 003."]), (key, "002."))):
        t = time.time()
        assert D.numbering_key([text], "0451002.MRL") == want
        assert time.time() - t < 3, time.time() - t


# ================================================================= a fuse land read from its datasheet and #349's codes

DS = "datasheet:https://www.example.com/fuse-datasheet.pdf"


def _item(mpn, maker, land, sym):
    return {"parameters": [{"name": "Manufacturer Part Number", "value": mpn}, {"name": "Manufacturer", "value": maker}],
            "footprint": {"source": land}, "symbol": {"source": sym}, "source": {"footprint": land, "symbol": sym}}


def test_a_fuse_land_read_with_the_generic_symbol_is_held_on_the_size_or_mount_its_part_number_says():
    from ecadlib import release_check as RC
    msg = RC.chip_size_problem(_item("0468003.NR", "Littelfuse", DS, "standard:Fuse"))
    assert msg and msg.startswith("chip size: MPN 0468003.NR is a 1206") and "datasheet read" in msg, msg
    assert "0603" in RC.chip_size_problem(_item("0467.500NR", "Littelfuse", DS, "standard:Fuse"))
    msg = RC.chip_size_problem(_item("MF-R300", "Bourns", DS, "standard:Polyfuse"))
    assert msg and msg.startswith("mount: MPN MF-R300 is a through-hole") and "two SMD pads" in msg, msg
    # nothing to compare: a part number with no size code (0451002.MRL), another maker's number of that form
    assert RC.chip_size_problem(_item("0451002.MRL", "Littelfuse", DS, "standard:Fuse")) is None
    assert RC.chip_size_problem(_item("MF-R300", "Yageo", DS, "standard:Polyfuse")) is None
    # as before: a read's land with the read's own pins, an EasyEDA land, a KiCad / standard land of the right size
    assert RC.chip_size_problem(_item("0468003.NR", "Littelfuse", DS, DS)) is None
    assert RC.chip_size_problem(_item("0468003.NR", "Littelfuse", "easyeda:C12345", "standard:Fuse")) is None
    assert RC.chip_size_problem(_item("0468003.NR", "Littelfuse", "standard:Fuse:Fuse_1206_3216Metric", "standard:Fuse")) is None
    assert "1206" in RC.chip_size_problem(_item("0468003.NR", "Littelfuse", "standard:Fuse:Fuse_0603_1608Metric", "standard:Fuse"))


def test_a_fuse_land_read_with_the_generic_symbol_is_held_on_a_size_the_bom_names():
    from ecadlib import librarian as L
    st = {"footprint": {"source": DS}, "symbol": {"source": "standard:Polyfuse"}}
    msg = L.chip_size_clash(st, {"description": "PTC RESET FUSE 6V 500MA 1206"}, {"description": ""})
    assert msg and "datasheet read" in msg and "1206" in msg, msg
    assert "0603" in L.chip_size_clash(st, {}, {"description": "Fuse 2A 0603"})
    assert "0603" in L.chip_size_clash(st, {}, {"value": "2A 0603"})
    assert L.chip_size_clash(st, {"description": "FUSE BRD MNT 2A 125VAC/VDC 2SMD"}, {"description": "", "value": "2A"}) is None
    assert L.chip_size_clash(st, {}, {"value": "1206"}) is None                     # a value that is only a number
    msg = L.chip_size_clash(dict(st, search_case="1206 (3216 Metric), Concave"), {}, {})       # the part search's case
    assert msg and "the part search package says 1206" in msg, msg
    assert L.chip_size_clash(dict(st, search_case="2-SMD, Square End Block"), {}, {}) is None
    # a read's land with the read's own pins: not compared, as before; a standard land: compared, as before
    assert L.chip_size_clash({"footprint": {"source": DS}, "symbol": {"source": DS}}, {}, {"description": "Fuse 0603"}) is None
    std = {"footprint": {"source": "standard:Fuse:Fuse_1206_3216Metric"}, "symbol": {"source": "standard:Fuse"}}
    assert L.chip_size_clash(std, {}, {"description": "Fuse 1206"}) is None
    assert "0603" in L.chip_size_clash(std, {}, {"description": "Fuse 0603"})



def test_a_fuse_land_read_with_the_generic_symbol_is_held_on_a_size_the_part_search_describes():
    """Second review 2026-12-09: the size check read the part search's package but never its description, and a
    Mouser row has no package: '1206' in the description left a fuse read from its datasheet ready on a land of
    another size."""
    from ecadlib import librarian as L
    st = {"footprint": {"source": DS}, "symbol": {"source": "standard:Fuse"}, "verify": []}
    row = {"src_description": "FUSE BRD MNT 2A 125VAC 63VDC 1206"}
    msg = L.chip_size_clash(st, {}, {}, row)
    assert msg and "the part search description says 1206" in msg and "datasheet read" in msg, msg
    assert msg in L.line_clashes(dict(st), {}, {}, row, "F")         # the hold the run writes
    for desc in ("FUSE BRD MNT 2A 125VAC/VDC 2SMD", "Surface Mount Fuses OMF 125V 1.25A", ""):   # the won fuses' own
        assert L.chip_size_clash(st, {}, {}, {"src_description": desc}) is None, desc
    assert L.chip_size_clash(st, {}, {}) is None and L.chip_size_clash(st, {}, {}, None) is None
    # a land with a size of its own is compared with the BOM's words only, as before
    std = {"footprint": {"source": "standard:Fuse:Fuse_0603_1608Metric"}, "symbol": {"source": "standard:Fuse"}}
    assert L.chip_size_clash(std, {}, {}, row) is None

@lite
def test_the_harness_parts_the_review_released_on_a_read_s_land_are_held(tmp_path, monkeypatch):
    """review t4_349 / t4_case: the read faked as 0451002.MRL's 6.1 x 2.69 mm land, its land-text check 'agreed'."""
    from tests.test_two_pad_fuse_1207 import _run, _tried
    for n, (line, said, pkg, why) in enumerate((
            ("F1,1,3A,,0468003.NR,Littelfuse,", "FUSE BRD MNT 3A 32VAC/VDC SMD", "", "chip size: MPN 0468003.NR is a 1206"),
            ("F1,1,3A,,MF-R300,Bourns,", "PTC RESET FUSE 30V 3A", "", "mount: MPN MF-R300 is a through-hole"),
            ("F1,1,,,1206L050YR,Littelfuse,", "PTC RESET FUSE 6V 500MA 1206", "1206 (3216 Metric), Concave",
             "but the part search package says 1206"))):
        it = _run(tmp_path / str(n), monkeypatch, line, _chip(), said=said, pkg=pkg)
        assert str((it.get("source") or {}).get("footprint")).startswith("datasheet:"), (line, it.get("source"), _tried(it))
        assert it["status"] == "held" and any(why in h for h in it.get("hold_reasons") or ()), \
            (line, it.get("hold_reasons"), _tried(it))
    # the stream's own part: no size in its part number or its words, released as before
    it = _run(tmp_path / "451", monkeypatch, "F4,1,,,0451002.MRL,Littelfuse,", _chip())
    assert it["status"] == "ready" and (it.get("source") or {}).get("symbol") == "standard:Fuse", (it.get("hold_reasons"), _tried(it))


# ================================================================= fuse_part: thermal, leaded, cartridge, blade fuses

NOT_A_TWO_PAD_FUSE = (     # (part search description, its package, the BOM line's words): review t1_hostile
    ("Thermal Fuse", "", ()), ("THERMAL FUSE 2A 250V", "", ()), ("THERMAL CUTOFF FUSE 73C", "", ()),
    ("Fuse, Thermal, 10A 250V, Axial", "Axial", ()), ("FUSE BOARD MOUNT 2A 125V AXIAL", "", ()),
    ("FUSE BOARD MOUNT 2A 125V AXIAL", "Axial", ()), ("FUSE BOARD MOUNT 2A 125V RADIAL", "Radial", ()),
    ("FUSE BRD MNT 2A 250VAC RADIAL", "Radial, Can", ()), ("PTC RESET FUSE 30V 1.1A RADIAL", "Radial", ()),
    ("PTC RESET FUSE 60V 750MA", "Radial, Disc", ()), ("FUSE 2A 125V", "Through Hole", ()), ("FUSE 2A 125V", "2-Axial", ()),
    ("FUSE 2A 125V", "Radial, 2 Leads", ()), ("FUSE 2A 125V TR5", "", ()), ("FUSE PCB MOUNT 2A 250V 8.5X8 TE5", "", ()),
    ("Fuse Pico II 2A axial leads", "", ()), ("PTC Resettable Fuse 0.5A Radial Leaded", "", ()), ("Polyfuse THT", "", ()),
    ("FUSE GLASS 5X20MM", "", ()), ("FUSE GLASS 2A 250VAC 5X20MM", "5mm x 20mm", ()), ("FUSE 2A 250VAC", "5mm x 20mm", ()),
    ("FUSE CRTRDGE 2A 250VAC 5X20MM", "5mm x 20mm", ()), ("FUSE CART 2A 250VAC 5X20MM", "", ()),
    ("FUSE CERAMIC 10A 250VAC 3AB 3AG", "3AB, 3AG, 1/4\" x 1-1/4\"", ()), ("FUSE 10A 250VAC", "1/4\" x 1-1/4\"", ()),
    ("Fuse Cartridge 6.3x32", "", ()), ("FUSE 2A 125V", "Cartridge, Glass", ()), ("FUSE 2A 125V", "Cartridge", ()),
    ("FUSE AUTO 10A 32VDC BLADE MINI", "Blade, Mini", ()), ("FUSE BLADE ATO 10A", "", ()), ("FUSE 2A 125V", "Blade", ()),
    ("FUSE, AUTOMOTIVE, BLADE", "", ()), ("FUSE 2A 125V", "Bolt", ()), ("Fuse Link", "", ()), ("FUSE LINK 2A", "", ()),
    ("FUSE 2A", "SOT-23", ()), ("FUSE 2A", "TO-220", ()),
    # the BOM line's own words say it as well
    ("FUSE BRD MNT 2A 125VAC 2SMD", "Nonstandard SMD", ("FUSE PTH ATO", "", "")),
    ("FUSE 2A", "", ("Mini blade fuse", "", "")),
    ("FUSE 2A", "", ("1A 250V AC DC Fuse Board Mount (Cartridge Style Excluded) Through Hole Radial, Rectangle", "", "")))

PLAIN_TWO_PAD_FUSES = (    # every fuse of the 1000-part replay as its part search calls it (review t1_replay) ...
    ("FUSE BOARD MOUNT 500MA 63VAC/VDC", "1206 (3216 Metric)", "0466.500NR", "Fuse"),
    ("FUSE BRD MNT 1A 63VAC 63VDC 1206", "1206 (3216 Metric)", "0466001.NR", "Fuse"),
    ("FUSE BRD MT 500MA 32VAC 32VDC", "0603 (1608 Metric)", "0467.500NR", "Fuse"),
    ("FUSE BRD MNT 2A 125VAC/VDC 2SMD", "2-SMD, Square End Block", "0451002.MRL", "Fuse"),
    ("FUSE BRD MNT 2A 125VAC/VDC 2SMD", "2-SMD, Square End Block with Holder", "0154002.DRT", "Fuse"),
    ("PTC RESET FUSE 6V 500MA 1206", "1206 (3216 Metric), Concave", "1206L050YR", "Polyfuse"),
    ("PTC RESET FUSE 15V 100MA 0603", "0603 (1608 Metric), Concave", "0603L010YR", "Polyfuse"),
    ("PTC RESET FUSE 12V 1.5A 1812", "1812 (4532 Metric), Concave", "1812L150/12DR", "Polyfuse"),
    ("PTC RESET FUSE 15V 500MA 1812", "1812 (4532 Metric), Concave", "MF-MSMF050-2", "Polyfuse"),
    ("PTC RESET FUSE 6V 500MA 0805", "0805 (2012 Metric), Concave", "MF-PSMF050X-2", "Polyfuse"),
    ("FUSE BOARD MOUNT 2A 32VDC 0603", "0603 (1608 Metric)", "SF-0603F200-2", "Fuse"),
    ("PTC RESET FUSE 24V 500MA 1206", "1206 (3216 Metric), Concave", "0ZCJ0050AF2E", "Polyfuse"),
    ("Surface Mount Fuses OMF 125V 1.25A", "", "3404.0010.11", "Fuse"),
    # ... and as other distributors and BOMs word one
    ("Surface Mount Fuses 125VAC 1A .078ohms 451 NANO2", "", "0451001.MRL", "Fuse"),
    ("Resettable Fuses - PPTC 6V 0.5A 1206", "", "X", "Polyfuse"), ("FUSE SMD 2410 2A", "", "X", "Fuse"),
    ("FUSE 2A 32V 0402", "0402 (1005 Metric)", "X", "Fuse"), ("Fuse 2-pin", "", "X", "Fuse"),
    ("FUSE BRD MNT 2A", "Square End Block with Holder, 2-SMD", "X", "Fuse"), ("FUSE BRD MNT 2A 125VAC 2SMD", "2-SMD, J-Lead", "X", "Fuse"),
    ("FUSE BRD MNT 500MA 600VAC/VDC 2SMD", "2-SMD, Square End Block", "X", "Fuse"))


def test_a_thermal_leaded_cartridge_or_blade_fuse_is_not_a_plain_two_pad_fuse():
    from ecadlib import stdparts as SP
    for said, pkg, line in NOT_A_TWO_PAD_FUSE:
        key, why = SP.fuse_part("F1", said, pkg, line, "X")
        assert key is None, (said, pkg, line, key, why)


def test_a_plain_chip_or_square_end_fuse_is_still_one():
    from ecadlib import stdparts as SP
    for said, pkg, mpn, want in PLAIN_TWO_PAD_FUSES:
        assert SP.fuse_part("F1", said, pkg, (), mpn)[0] == want, (said, pkg, SP.fuse_part("F1", said, pkg, (), mpn))
    # DigiKey's long description of a board-mount fuse says what it is not: "(Cartridge Style Excluded)"
    long = "500 mA AC/DC 63 V Fuse Board Mount (Cartridge Style Excluded) Surface Mount 1206 (3216 Metric)"
    assert SP.fuse_part("F1", "FUSE BOARD MOUNT 500MA 63VAC/VDC", "1206 (3216 Metric)", (long, "", "500mA"),
                        "0466.500NR")[0] == "Fuse"
    assert SP.fuse_part("F1", long, "", (), "0466.500NR")[0] == "Fuse"


def test_a_long_run_of_spaces_in_a_fuse_s_description_takes_no_time():
    # review 2026-12-09 (review2_smalls item 5): a terminal count, a cartridge size and DigiKey's "(Cartridge Style
    # Excluded)" were each sought with two runs of spaces side by side, so 20 000 spaces after a "5" took 40 s
    import time
    from ecadlib import stdparts as SP
    for said, line in (("FUSE BRD MNT 2A 5" + " " * 20000 + "y", ()), ("FUSE BRD MNT 2A 1/4" + " " * 20000 + "y", ()),
                       ("FUSE BRD MNT 2A", ("5" + "\t" * 20000 + "y", ""))):
        t = time.time()
        assert SP.fuse_part("F1", said, "", line, "X")[0] == "Fuse"
        assert time.time() - t < 3, time.time() - t
    # ... and they still read what they did
    assert SP.FUSE_TERMINALS.findall("2 - SMD, 3 terminal, 4pin, 0603 SMD") == ["2", "3", "4"]
    assert SP.fuse_part("F1", "FUSE CRTRDGE 2A 5 mm x 20 mm", "", (), "X")[0] is None
    assert SP.fuse_part("F1", "FUSE GLASS 1/4\" x 1-1/4\"", "", (), "X")[0] is None
    assert SP.CARTRIDGE_EXCLUDED.sub("|", "Fuse Board Mount  (Cartridge Style Excluded) 1206") == "Fuse Board Mount  | 1206"


# ================================================================= src_datasheet: a saved read, no API key

class _NoKeyReader:
    """A reader made with no API key (`ecadlib librarian --refresh` run without one, online) that holds a saved answer
    for the part: cached() answers as Reader._result does, processing the saved read with the job's fuse word."""
    cfg, estimate_only, model, assistant, deferred = {}, False, "m", None, False
    offline = property(lambda self: False, lambda self, v: None)    # (run() sets these for --offline: not this run)
    key = property(lambda self: None, lambda self, v: None)

    def __init__(self, ext):
        import types
        self.ext, self.jobs = ext, []
        self.results = types.SimpleNamespace(any=lambda: True)

    def job(self, part, urls, hint, name=None, fp_needed=True, mpn=None, maker=None, **k):
        return {"url": urls[0][0], "where": urls[0][1], "part": part, "name": name, "data": b"%PDF-1.4", "key": part}

    def cached(self, job):
        import copy
        from tests.test_two_pad_fuse_1207 import LAND_TEXT
        self.jobs.append(dict(job))
        res = D.process(copy.deepcopy(self.ext), job["part"], job["url"], two_pad=job.get("two_pad"))
        res["sidecar"]["pdf"] = {"url": job["url"], "where": job["where"]}
        res["cross_check"] = copy.deepcopy(LAND_TEXT)
        return res

    def drawings(self, job, package=None):
        """The separate look at the maker's drawing, saved with the read (drawing_read)."""
        from tests.test_two_pad_fuse_1207 import _land_look
        return _land_look(self.ext)


@lite
def test_a_no_key_run_builds_a_fuse_from_its_saved_read_as_a_keyed_run_does(tmp_path, monkeypatch):
    from ecadlib import bom_triage as T, librarian as L
    from tests.test_two_pad_fuse_1207 import QUIET, _tried
    real = T.triage

    def fake(lines, *a, **k):
        rows = real(lines, *a, **k)
        for r in rows:
            r.update(src_package="2-SMD, Square End Block", src_package_from="digikey", src_datasheet=URL,
                     src_description="FUSE BRD MNT 2A 125VAC/VDC 2SMD", src_description_from="digikey")
        return rows
    monkeypatch.setattr(T, "triage", fake)
    rd = _NoKeyReader(_chip())
    (tmp_path / "bom.csv").write_text("Designator,Qty,Value,Footprint,MPN,Manufacturer,Description\n"
                                      "F4,1,,,0451002.MRL,Littelfuse,\n", encoding="utf-8")
    it, = L.run(tmp_path / "bom.csv", out=tmp_path / "out", sources=["datasheet"], offline=True,
                cache=tmp_path / "cache", rules={}, log=QUIET, reader=rd)
    assert [j.get("two_pad") for j in rd.jobs] == ["Fuse"], rd.jobs
    assert [j["key"] for j in rd.jobs] == ["0451002.MRL"], rd.jobs         # the saved answer looked up as before
    # and the BOM's and the part search's words a bridge rescue checks against, as a keyed run gives them (bridge_land)
    assert rd.jobs[0].get("search_case") == "2-SMD, Square End Block" and "bom_text" in rd.jobs[0], rd.jobs
    assert (it.get("source") or {}).get("symbol") == "standard:Fuse", (it.get("source"), _tried(it))
    assert it["status"] == "ready", (it.get("hold_reasons"), _tried(it))
