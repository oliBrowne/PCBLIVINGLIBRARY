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
                "5 k.s. Kelvin source", "5 n.c. Not connected", "5 N.C. (Note 1) No Connection", "5 Vref Reference", "(5) Fb Feedback"):
        for doc in ({2: page + row + "\n"}, {2: page.replace("TAB", row + "\nTAB")}, {2: page, 3: row + "\n"}):
            assert PT.check(doc, pins, pin_count=5)["status"] != "agreed", (row, doc)
    for row in ("P5 VOUT", "05 VOUT", "5 mm Body width", "Rev 05 December", "105 KS", "5 Pin configuration",
                "5 May 2013 Product data sheet", "5 Test circuit", "5 Thermal characteristics"):       # the tab itself, or no pin's number
        assert PT.check({2: page, 3: row + "\n"}, pins, pin_count=5)["status"] == "agreed", row
