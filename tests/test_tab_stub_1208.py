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
    assert SP.identify_tab(D2PAK, IR, "TO-263-2")[0] == "TO-263-2"            # the read places the stub
    assert SP.identify_tab(NO_STUB, IR, "TO-263-2")[0] == "TO-263-2"          # or leaves it out
    assert "cut under the tab" in SP.identify_tab(D2PAK, IR, "TO-263-2")[1]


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
            "pin_positions": [{"number": "1", "side": "L", "offset": -2.28}, {"number": "2", "side": "L", "offset": 0.0},
                              {"number": "3", "side": "L", "offset": 2.28}],
            "body_length": {"min": 6.35, "max": 6.73}}
    assert SP.identify_tab(dpak, IR, "TO-252-2")[0] == "TO-252-2"
    assert SP.identify_tab(dpak, IR)[0] == "TO-252-3_TabPin2"


def test_the_tabs_own_pin_leaves_the_symbol_when_the_land_numbers_the_tab_as_the_cut_lead():
    pins = [{"num": n, "name": v} for n, v in IR]
    for read in (D2PAK, NO_STUB):
        st = {"review": []}
        res = L.drop_joined_tab({"spec": read, "symbol": {"pins": pins}}, SP.spec("TO-263-2"), st)
        assert [q["num"] for q in res["symbol"]["pins"]] == ["1", "2", "3"], read["pin_positions"]
        assert st["review"] and "no pin 4" in st["review"][0]
    # a tab on a net no other pin has keeps its pin (nothing to join it to)
    st = {"review": []}
    other = [{"num": n, "name": v} for n, v in (("1", "G"), ("2", "D"), ("3", "S"), ("4", "VBB"))]
    res = L.drop_joined_tab({"spec": NO_STUB, "symbol": {"pins": other}}, SP.spec("TO-263-2"), st)
    assert [q["num"] for q in res["symbol"]["pins"]] == ["1", "2", "3", "4"] and not st["review"]
