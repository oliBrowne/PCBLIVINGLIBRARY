"""A tab package whose drawing names only its family ("D2Pak (TO-263AB)") takes the lead count the BOM gives it
(TO-263-2), and then the land's tab number may be the middle lead cut short under the tab, on the tab's net (110-part
benchmark 2026-12-08, IRFS4115: IR's lead assignments 1 Gate, 2 and 4 Drain, 3 Source; KiCad's TO-263-2 numbers
the tab 2). Without a count from the BOM, nothing changes."""
from ecadlib import librarian as L, stdparts as SP

LEADS3 = [{"number": "1", "side": "L", "offset": -2.54}, {"number": "2", "side": "L", "offset": 0.0},
          {"number": "3", "side": "L", "offset": 2.54}]
D2PAK = {"name": "D2Pak (TO-263AB)", "package_type": "gullwing", "tab": {"number": "4", "side": "R"},
         "pin_positions": LEADS3, "body_length": {"min": 9.65, "max": 10.67}}
NO_STUB = dict(D2PAK, pin_positions=[p for p in LEADS3 if p["number"] != "2"])
IR = [("1", "Gate"), ("2", "Drain"), ("3", "Source"), ("4", "Drain")]


def test_the_boms_count_makes_the_middle_lead_on_the_tabs_net_the_cut_one():
    assert SP.identify_tab(D2PAK, IR, "TO-263-2")[0] == "TO-263-2"            # the read places the stub, the drawing
    assert SP.identify_tab(NO_STUB, IR, "TO-263-2")[0] == "TO-263-2"          # is JEDEC's TO-263AB; or leaves it out
    assert "cut under the tab" in SP.identify_tab(D2PAK, IR, "TO-263-2")[1]


def test_a_full_middle_lead_is_never_dropped_on_the_boms_word_alone():
    # review 2026-12-08: a regulator's three full leads (1 IN, 2 GND, 3 OUT, tab GND) drawn under a family name only,
    # a BOM that says TO-263-2: the drawing places lead 2 and nothing says it is cut, so the BOM does not decide
    reg = [("1", "IN"), ("2", "GND"), ("3", "OUT"), ("4", "GND")]
    for name in ("D2PAK", "TO-263", "D2Pak (TO-263AA)", "DDPAK"):
        assert SP.identify_tab(dict(D2PAK, name=name), reg, "TO-263-2")[0] == "TO-263-3_TabPin2", name
    assert SP.identify_tab(dict(D2PAK, name="D2PAK", description="TO-263AB"), reg, "TO-263-2")[0] == "TO-263-2"
    assert SP.identify_tab(dict(D2PAK, drawing="TO-263AB 2L"), reg, "TO-263-2")[0] == "TO-263-2"
    # TO-263AB is two leads and the tab: a BOM counting three is no stub
    assert SP.identify_tab(D2PAK, IR, "TO-263-3")[0] == "TO-263-3_TabPin2"
    # the drawing numbers the tab 2 and places three leads: as before the BOM's count was read
    tab2 = dict(D2PAK, name="D2PAK", tab={"number": "2", "side": "R"})
    assert SP.identify_tab(tab2, [("1", "IN"), ("2", "GND"), ("3", "OUT")], "TO-263-2")[0] == "TO-263-3_TabPin2"
    # DPAK: no JEDEC name settles it, so a placed middle lead keeps its pad
    dpak = {"name": "DPAK", "package_type": "gullwing", "tab": {"number": "4", "side": "R"},
            "pin_positions": [{"number": "1", "side": "L", "offset": -2.28}, {"number": "2", "side": "L", "offset": 0.0},
                              {"number": "3", "side": "L", "offset": 2.28}],
            "body_length": {"min": 6.35, "max": 6.73}}
    assert SP.identify_tab(dpak, reg, "TO-252-2")[0] == "TO-252-3_TabPin2"
    nostub = dict(dpak, pin_positions=[p for p in dpak["pin_positions"] if p["number"] != "2"])
    assert SP.identify_tab(nostub, reg, "TO-252-2")[0] == "TO-252-2"          # the drawing leaves it out: cut


def test_without_a_count_from_the_bom_nothing_changes():
    assert SP.identify_tab(D2PAK, IR)[0] == "TO-263-3_TabPin2"
    assert SP.identify_tab(NO_STUB, IR)[0] is None
    assert SP.identify_tab(D2PAK, IR, "D2PAK")[0] == "TO-263-3_TabPin2"      # a BOM name with no count
    assert SP.identify_tab(D2PAK, IR, "TO-263-3")[0] == "TO-263-3_TabPin2"
    assert SP.identify_tab(D2PAK, IR, "TO-252-2")[0] == "TO-263-3_TabPin2"   # another family's count: not this one's
    # the drawing's own count wins over the BOM's
    assert SP.identify_tab(dict(D2PAK, name="TO-263-3"), IR, "TO-263-2")[0] == "TO-263-3_TabPin2"


def test_the_stub_must_be_on_the_tabs_net():
    other = [("1", "G"), ("2", "D"), ("3", "S"), ("4", "S")]                    # tab on the source: no lead 2 there
    assert SP.identify_tab(D2PAK, other, "TO-263-2")[0] is None
    assert SP.identify_tab(NO_STUB, [("1", "G"), ("3", "S"), ("4", "D")], "TO-263-2")[0] is None   # no pin 2 at all
    # a diode whose tab is on pin 1's net still gets KiCad's TabPin1, BOM count or not (C3D08060G)
    c3d = {"name": "TO-263-2", "package_type": "gullwing", "tab": {"number": "3", "side": "R"},
           "pin_positions": [{"number": "1", "side": "L", "offset": -2.54}, {"number": "2", "side": "L", "offset": 2.54}],
           "body_length": {"min": 9.65, "max": 10.67}}
    assert SP.identify_tab(c3d, [("1", "K"), ("2", "A"), ("3", "K")], "TO-263-2")[0] == "TO-263-2_TabPin1"


def test_dpak_too():
    dpak = {"name": "D-Pak (TO-252AA)", "package_type": "gullwing", "tab": {"number": "4", "side": "R"},
            "pin_positions": [{"number": "1", "side": "L", "offset": -2.28}, {"number": "3", "side": "L", "offset": 2.28}],
            "body_length": {"min": 6.35, "max": 6.73}}
    assert SP.identify_tab(dpak, IR, "TO-252-2")[0] == "TO-252-2"
    assert SP.identify_tab(dpak, IR)[0] is None


def test_the_tabs_own_pin_leaves_the_symbol_when_the_land_numbers_the_tab_as_the_cut_lead():
    pins = [{"num": n, "name": v} for n, v in IR]
    for read in (D2PAK, NO_STUB):
        st = {"review": []}
        res = L.drop_joined_tab({"spec": read, "symbol": {"pins": pins}}, SP.spec("TO-263-2"), st)
        assert [q["num"] for q in res["symbol"]["pins"]] == ["1", "2", "3"], read["pin_positions"]
        assert st["review"] and "no pin 4" in st["review"][0]
    # a polygon tab is measured by its box, so the biggest pad is the tab even when it has no w and h
    poly = {"pad_table": {"pads": [{"number": "1", "x": -4.0, "y": -2.54, "w": 2.0, "h": 1.0},
                                   {"number": "3", "x": -4.0, "y": 2.54, "w": 2.0, "h": 1.0},
                                   {"number": "2", "polygon": [{"x": 0, "y": -5}, {"x": 8, "y": -5}, {"x": 8, "y": 5},
                                                               {"x": 0, "y": 5}]}]}}
    st = {"review": []}
    res = L.drop_joined_tab({"spec": NO_STUB, "symbol": {"pins": pins}}, poly, st)
    assert [q["num"] for q in res["symbol"]["pins"]] == ["1", "2", "3"] and st["review"]
    # a tab on a net no other pin has keeps its pin (nothing to join it to)
    st = {"review": []}
    other = [{"num": n, "name": v} for n, v in (("1", "G"), ("2", "D"), ("3", "S"), ("4", "VBB"))]
    res = L.drop_joined_tab({"spec": NO_STUB, "symbol": {"pins": other}}, SP.spec("TO-263-2"), st)
    assert [q["num"] for q in res["symbol"]["pins"]] == ["1", "2", "3", "4"] and not st["review"]


def test_the_cross_check_settles_the_tab_count_with_the_boms_count_too():
    # a second read that counts the tab as an exposed pad, one pin less: the land the BOM's count settles is built
    from ecadlib import crosscheck as CC
    for first, plain in ((dict(D2PAK, pin_count=4), "TO-263-3_TabPin2"), (dict(NO_STUB, pin_count=4), None)):
        second = {k: v for k, v in dict(first, pin_positions=None, tab=None, pin_count=3,
                                        exposed_pad={"length": {"min": 7.5, "max": 8.0},
                                                     "width": {"min": 6.0, "max": 6.5}}).items() if v is not None}
        for bom, want in ((None, plain), ("TO-263-2", "TO-263-2")):
            c = CC.against_read(CC.critical(first), CC.critical(second), IR, IR)
            c.update(source="second read", against="second read (m)")
            assert c["status"] == "disagreed"
            assert CC._settle_tab([c], first, IR, bom) == want, (first["pin_positions"], bom)
            assert c["status"] == ("agreed" if want else "disagreed")
    reg = [("1", "IN"), ("2", "GND"), ("3", "OUT"), ("4", "GND")]               # a full middle lead: the BOM's word
    first = dict(D2PAK, name="D2PAK", pin_count=4)                              # alone settles nothing new
    second = {k: v for k, v in dict(first, pin_positions=None, tab=None, pin_count=3,
                                    exposed_pad={"length": {"min": 7.5, "max": 8.0},
                                                 "width": {"min": 6.0, "max": 6.5}}).items() if v is not None}
    c = CC.against_read(CC.critical(first), CC.critical(second), reg, reg)
    c.update(source="second read", against="second read (m)")
    assert CC._settle_tab([c], first, reg, "TO-263-2") == "TO-263-3_TabPin2"


def test_the_reads_own_words_for_three_leads_stop_the_boms_count():
    # review 2026-12-08 (2): a read that says three leads but places only 1 and 3 (both reads missed the full middle
    # lead) is not taken as a two-lead D2PAK on the BOM's word
    reg = [("1", "IN"), ("2", "GND"), ("3", "OUT"), ("4", "GND")]
    for said in ({"description": "D2PAK, JEDEC TO-263AA"}, {"name": "TO-263AA"}, {"description": "TO-263-3"},
                 {"description": "D2PAK, 3 Leads + Tab"}, {"source": {"drawing": "TO-263AA (3 leads + tab)"}},
                 {"source": {"drawing": "TO-263-3"}}, {"description": "Three-lead D2PAK"}, {"description": "TO-263 (3L)"},
                 {"description": "TO-263, 3 leads"}, {"description": "D2PAK (3-Lead)"},
                 {"name": "DDPAK/TO-263 (KTT)", "description": "KTT (R-PSFM-G3)"},
                 {"description": "D2PAK, 3 terminals + tab"}):
        assert SP.identify_tab(dict(dict(NO_STUB, name="D2PAK"), **said), reg, "TO-263-2")[0] is None, said
    assert SP.identify_tab(dict(NO_STUB, name="D2PAK", description="N-channel MOSFET, D2PAK (2 Leads + Tab)"), reg,
                           "TO-263-2")[0] == "TO-263-2"
    # an N.C. lead is on no net: the tab's N.C. does not make it the cut middle lead
    nc = [("1", "G"), ("2", "NC"), ("3", "S"), ("4", "NC")]
    assert SP.identify_tab(NO_STUB, nc, "TO-263-2")[0] is None


def test_a_stub_is_released_only_on_the_datasheets_own_two_lead_name_and_an_empty_place():
    # review 2026-12-08 (3): nothing in a read tells a cut stub from a full lead it missed, so a stub land taken on the
    # BOM's count is built but held unless the read's own words name the two-lead package and it places no lead there
    drawn = SP.stub_unconfirmed(D2PAK, "TO-263-2", IR, "TO-263-2")
    assert drawn and "places lead 2" in drawn                                    # TO-263AB, the stub drawn
    assert SP.stub_unconfirmed(NO_STUB, "TO-263-2", IR, "TO-263-2") is None      # TO-263AB, nothing drawn there
    plain = dict(NO_STUB, name="D2PAK")                                         # no two-lead name: held
    assert SP.identify_tab(plain, IR, "TO-263-2")[0] == "TO-263-2"
    assert "BOM's 'TO-263-2' and the drawing's 2 leads alone" in SP.stub_unconfirmed(plain, "TO-263-2", IR, "TO-263-2")
    said = dict(plain, description="N-channel MOSFET, D2PAK (2 Leads + Tab)")
    assert SP.stub_unconfirmed(said, "TO-263-2", IR, "TO-263-2") is None
    code = dict(plain, source={"drawing": "D2Pak (TO-263AB)", "page": 7})       # the drawing code, where to_spec puts it
    assert SP.stub_unconfirmed(code, "TO-263-2", IR, "TO-263-2") is None
    # no stub land: nothing to say
    assert SP.stub_unconfirmed(D2PAK, "TO-263-3_TabPin2", IR) is None
    c3d = {"name": "TO-263-2", "package_type": "gullwing", "tab": {"number": "3", "side": "R"},
           "pin_positions": [{"number": "1", "side": "L", "offset": -2.54}, {"number": "2", "side": "L", "offset": 2.54}],
           "body_length": {"min": 9.65, "max": 10.67}}
    assert SP.stub_unconfirmed(c3d, "TO-263-2_TabPin1", [("1", "K"), ("2", "A"), ("3", "K")], "TO-263-2") is None
    assert SP.stub_unconfirmed(D2PAK, "nothing", IR, "TO-263-2") is None


def test_a_read_named_with_the_boms_count_takes_the_cut_middle_lead_too():
    # the 110 stand-in run 2026-12-08: the read named itself after the BOM's package hint, "TO-263-2", drew JEDEC's
    # TO-263AB with leads 1 and 3 and the tab 4, and its pin table puts 2 and 4 on the drain: KiCad's TO-263-2 (tab 2),
    # released on the datasheet's own two-lead name (before, no land fitted and the read's own pads were built)
    named = dict(NO_STUB, name="TO-263-2", drawing="TO-263AB")
    assert SP.identify_tab(named, IR, "TO-263-2")[0] == "TO-263-2"
    assert SP.stub_unconfirmed(named, "TO-263-2", IR, "TO-263-2") is None
    # without the two-lead name the land is built but waits for a person, as with a name that counts nothing
    bare = dict(named, drawing=None)
    assert SP.identify_tab(bare, IR, "TO-263-2")[0] == "TO-263-2"
    assert "cut under the tab" in SP.identify_tab(bare, IR, "TO-263-2")[1]
    assert SP.stub_unconfirmed(bare, "TO-263-2", IR, "TO-263-2")
    # a drawn middle lead is still never dropped on that word: built, held
    drawn = dict(D2PAK, name="TO-263-2", drawing="TO-263AB")
    assert SP.stub_unconfirmed(drawn, SP.identify_tab(drawn, IR, "TO-263-2")[0], IR, "TO-263-2")
    # a name that counts otherwise than the BOM keeps its own count (no stub), and no BOM count, no stub
    assert SP.identify_tab(dict(NO_STUB, name="TO-263-3", drawing="TO-263AB"), IR, "TO-263-2")[0] != "TO-263-2"
    assert SP.identify_tab(named, IR)[0] is None
    assert SP.identify_tab(named, IR, "D2PAK")[0] is None


def test_review_1208_the_boms_hint_repeated_by_the_read_is_not_the_datasheets_word():
    # a read named "TO-263-2 (TO-263AB)" after a BOM's hint of the same words, leads 1 and 3 drawn, a regulator's pins:
    # its full middle lead may be one the read missed, so the land is built but waits for a person
    reg = [("1", "IN"), ("2", "GND"), ("3", "OUT"), ("4", "GND")]
    echo = dict(NO_STUB, name="TO-263-2 (TO-263AB)")
    got = SP.identify_tab(echo, reg, "TO-263-2 (TO-263AB)")[0]
    assert got == "TO-263-2" and SP.stub_unconfirmed(echo, got, reg, "TO-263-2 (TO-263AB)")
    # the datasheet's own drawing code still counts when the BOM does not say it
    own = dict(NO_STUB, name="TO-263-2", drawing="TO-263AB")
    assert SP.stub_unconfirmed(own, SP.identify_tab(own, reg, "TO-263-2")[0], reg, "TO-263-2") is None


def test_review_1208_no_cut_middle_lead_for_a_sot223():
    # SOT-223's middle lead is never cut: a read named with the BOM's count keeps KiCad's TabPin2 land, as before
    sot = {"name": "SOT-223-3", "package_type": "gullwing", "tab": {"number": "2", "side": "R"},
           "pin_positions": [{"number": n, "side": "L", "offset": o} for n, o in (("1", -2.3), ("2", 0.0), ("3", 2.3))],
           "body_length": {"min": 6.3, "max": 6.7}}
    pins = [("1", "GND"), ("2", "OUT"), ("3", "IN"), ("4", "OUT")]
    assert SP.identify_tab(sot, pins, "SOT-223-3")[0] == "SOT-223-3_TabPin2"
    assert SP.identify_tab(dict(sot, name="SOT-223"), pins, "SOT-223-3")[0] == "SOT-223-3_TabPin2"
