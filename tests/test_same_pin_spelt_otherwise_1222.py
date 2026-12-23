"""Right KiCad symbols held because the drawing spells a pin's name a little otherwise, or because the second read said
which drawing on the page it did not use (998-part replay, 2026-12-22: MAX7219, MAX3232, nRF52832, PCF85063ATL)."""
from ecadlib import pin_drawing as P, pin_text as PT


def test_an_underscore_is_a_space():
    names = (["DIG_0", "DIG_1"], ["DIG 0", "DIG 1"])
    assert P.same_pin("other", "2", "DIG_0", "DIG 0", names)
    assert not P.same_pin("other", "2", "DIG_0", "DIG 1", names)
    assert not P.same_pin("other", "2", "~{CS}_A", "CS A", (["~{CS}_A"], ["CS A"]))      # a mark on one side only


def test_kicads_vs_plus_is_the_drivers_v_plus():
    sym, drawn = ["C1+", "VS+", "C1-", "VS-", "VCC", "GND"], ["C1+", "V+", "C1-", "V-", "VCC", "GND"]
    assert P.same_pin("other", "2", "VS+", "V+", (sym, drawn)) and P.same_pin("other", "6", "VS-", "V-", (sym, drawn))
    for a, b in (("VS+", "V-"), ("VS-", "V+"), ("VS+", "VCC"), ("VCC", "V+")):
        assert not P.same_pin("other", "2", a, b, (sym, drawn)), (a, b)
    assert not P.same_pin("other", "2", "VS+", "V+", (sym + ["V+/IN"], drawn))
    assert not P.same_pin("other", "2", "VS+", "V+", (sym, drawn + ["VS+(OUT)"]))
    # a part with both names, or two pins of one: which is which is not known
    assert not P.same_pin("other", "2", "VS+", "V+", (sym + ["V+"], drawn))
    assert not P.same_pin("other", "2", "VS+", "V+", (sym, drawn + ["VS+"]))
    assert not P.same_pin("other", "2", "VS+", "V+", (sym, drawn + ["V+"]))


def test_a_note_on_another_packages_drawing_is_no_doubt():
    pkg = ["QFN-48-1EP_6x6mm_P0.4mm"]
    note = "Figure 2 used; the WLCSP ball drawing on page 16 is a different package and unlabelled in the picture."
    doubt = lambda n, title="QFN48", p=pkg: bool(P.DOUBT.search(P.own_notes(n, title, p)))
    assert P.DOUBT.search(note) and not doubt(note)
    assert not doubt("Other drawings on pages 3 and 4 (SO8, TSSOP8) are other packages. The bar is written /INT.",
                     "DFN2626-10", ["DFN-10-1EP_2.6x2.6mm_P0.5mm"])
    assert not doubt("Figure 1a used; WSON/USON and WLCSP drawings are other packages.", "8-pin SOIC 150-mil/208-mil",
                     ["SOIC-8_3.9x4.9mm_P1.27mm"])
    assert doubt(note, "") and doubt(note, "QFN") and doubt(note, "QFN32")       # the drawing read is not named as this one
    assert "different" not in P.own_notes(note, "QFN", pkg, 48) and "different" in P.own_notes(note, "QFN", pkg, 32)
    assert doubt("The QFN48 drawing on page 16 is a different package.")         # it speaks of the drawing it read
    assert doubt(note + " Pin 4 is hard to read.") and doubt("The drawing, partly unreadable, is another package.")
    assert doubt("The drawing used is probably of another package.") and doubt("It may be another package.")


def test_a_remark_on_the_drawing_the_read_used_stays_a_doubt():
    """Stress test of #491: only a sentence that names another package and says nothing else is set aside."""
    pkg = ["SOIC-8_3.9x4.9mm_P1.27mm"]
    doubt = lambda n: bool(P.DOUBT.search(P.own_notes(n, "SOIC-8", pkg, 8)))
    assert not doubt("Figure 1 used; the DFN drawing on page 4 is a different package.")
    for n in ("The pinout drawing read is a different package.", "The drawing is a different package, so the pin order may not apply.",
              "All pinout drawings are other packages.", "The drawing used is another package, the 8-lead one was not found.",
              "Pin numbers taken from the DIP drawing, the SOIC drawing is a different package.", "Drawing is a different package.",
              "The DIP drawing read is a different package.", "This DIP drawing is a different package.",
              "The SO drawing is a different package.", "The SOP-16 drawing is a different package.",
              "The DFN and SOIC drawings are different packages.", "The DIP drawing, copied here, is another package.",
              "The DIP drawing is a different package than the ordered part."):
        assert doubt(n), n
    assert P.DOUBT.search(P.own_notes("The WSON drawing is another package.", "VDFN-8", ["DFN-8-1EP_3x3mm_P0.65mm"], 8))


def test_a_no_lead_package_named_by_its_body_size():
    assert P.families(["DFN2626-10"]) == {("DFN", "10")} and P.families(["DFN-10"]) == {("DFN", "10")}
    assert P.families(["SOIC 208-mil"]) == {("SOIC", "")} == P.families(["8-pin SOIC 150/208-mil"])      # Winbond
    assert P.same_package("8-pin SOIC 208mil", ["SOIC-8_5.3x5.3mm_P1.27mm"]) is None
    assert P.same_package("SOIC-16 300-mil", ["SOIC-8_5.3x5.3mm_P1.27mm"])
    assert P.families(["SOT-23-5"]) == {("SOT", "23")}


def test_a_lead_with_the_tabs_number_in_another_spelling_keeps_the_tab_held():
    """The tab's row stands for pin 5 only while no other line gives a lead the number 5 (stress test of #480)."""
    page = "Pin Name Function\n1 VIN Input\n2 EN Enable\n3 GND Ground\n4 FB Feedback\nTAB VOUT Output\n"
    pins = [("1", "VIN"), ("2", "EN"), ("3", "GND"), ("4", "FB"), ("5", "VOUT")]
    assert PT.check({2: page}, pins, pin_count=5)["status"] == "agreed"
    for row in ("5 KS", "P5 KS", "05 KS", "P05 KS", "5 ks Kelvin source", "5 s Source sense", "5 ks", "No.5 KS",
                "T5 KS", "P-5 KS", "5 Kelvin source", "Kelvin source 5", "5 Source sense", "\uff15 KS",
                "5 P5 Port pin", "P5 5 Port pin", "5 T5 Test", "5 ks kelvin source", "5 Ks Kelvin Source",
                "5 k.s. Kelvin source", "5 n.c. Not connected", "5 N.C. (Note 1) No Connection", "5 Vref Reference", "(5) Fb Feedback",
                "5 on", "5 On On/off control", "5 In Input voltage", "5 on Enable input"):
        for doc in ({2: page + row + "\n"}, {2: page.replace("TAB", row + "\nTAB")}, {2: page, 3: row + "\n"}):
            assert PT.check(doc, pins, pin_count=5)["status"] != "agreed", (row, doc)
    for row in ("P5 VOUT", "05 VOUT", "5 mm Body width", "Rev 05 December", "105 KS", "5 Pin configuration",
                "5 May 2013 Product data sheet", "5 Test circuit", "5 Thermal characteristics",
                "5 out of 10 parts", "5 on page 7", "5 in", "5 on the board"):       # the tab itself, or no pin's number
        assert PT.check({2: page, 3: row + "\n"}, pins, pin_count=5)["status"] == "agreed", row


def test_out_and_on_are_pin_names_where_a_row_ends_or_describes_them():
    for row in ("5 out", "5 Out Output voltage", "5. Out", "5 on", "5 On On/off control", "5 In Input"):
        assert PT._numbers_a_name(row, "5", "D"), row                    # (another name than the tab's)
    for row in ("5 out of 10", "5 on page 7", "5 in", "5 in wide", "5 Pin configuration"):
        assert not PT._numbers_a_name(row, "5", "D"), row


def test_a_name_that_holds_the_other_rail_anywhere_keeps_them_apart():
    """Stress test of #491: VS+ is not the drawing's V+ when the drawing has a VS+ of its own, however it is written."""
    base = ["C1+", "C1-", "T1IN", "GND", "VCC"]
    same = lambda more: P.same_pin("other", "2", "VS+", "V+", (base + ["VS+", "V-"], base + ["V+", "V-", *more]))
    assert same([]) and same(["VSS", "VSPI", "-VS"])
    for x in ("VS+", "Vs+", "VS+_OUT", "VS+-SENSE", "EN[VS+]", "EN, VS+", "VS+1", "VSP", "VS(+)", "+VS", "OUT(VS+)"):
        assert not same([x]), x
    assert not same(["V+1"]) and not same(["+V"])


def test_a_d2pak_is_a_to_263_under_another_name():
    """STP55NF06L (TO-220): 'D2PAK and I2PAK pictures are other packages' is no doubt; on a TO-263 it is."""
    note = "D2PAK and I2PAK pictures on page 1 are other packages."
    for ours in ("TO-220", "TO-220AB", "TO-247-3", "SOIC-8"):
        assert P.own_notes(note, ours, (ours,), 3) == "", ours
    for ours in ("TO-263-3", "TO-263AB", "TO-262", "TO262-3", "D2PAK", "D2PAK (TO-263)", "TO"):
        assert P.own_notes(note, ours, (ours, "TO-263-3"), 3) == note, ours
    assert P.own_notes(note, "TO-220", ("TO-220-3", "I2PAK"), 3) == note
    d2, d1 = "The D2PAK drawing on page 9 is a different package.", "The DPAK drawing on page 9 is a different package."
    for ours, same, other in (("SOT404", d2, d1), ("SOT-428", d1, d2)):          # Nexperia's numbers for the two
        assert P.own_notes(same, ours, (ours,), 3) == same and P.own_notes(other, ours, (ours,), 3) == "", ours
