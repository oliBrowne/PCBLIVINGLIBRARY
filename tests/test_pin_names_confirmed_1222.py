"""Right parts held because nothing separate confirmed their pin names, though the maker's own page says them
(2026-12-22). The page texts are short stand-ins, not the PDFs'."""
from ecadlib import pin_drawing as PD
from ecadlib import pin_text as PT

MOS = [("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D")]
MB = ("Table 2. Pinning information\nPin Symbol Description Simplified outline\n1 S source\n2 S source\n3 S source\n"
      "4 G gate\nmb D mounting base; connected to\ndrain\n6. Ordering information\n")


def test_a_mounting_base_row_confirms_the_tab_by_its_name():
    # Nexperia counts the mounting base among the package's pins (SOT669: 5) and prints it as 'mb'
    v = PT.check({2: MB}, MOS, pin_count=5)
    assert v["status"] == "agreed" and v["pins"] == 5, v
    assert PT.check({2: MB}, MOS, pin_count=4)["status"] == "agreed"
    assert PT.check({2: MB.replace("source", "Source").replace("gate", "Gate") + "1 432\n1 2 3 4\n"}, MOS, pin_count=5)["status"] == "agreed"
    fin = "Pin No. Pin Name Pin Function\n1 Vcc Power Supply Pin\n2 N.C. No Connection\n3 Vo Output Pin\nFIN GND GND\n"
    rom = [("1", "Vcc"), ("2", "N.C."), ("3", "Vo"), ("4", "GND")]
    assert PT.check({3: fin}, rom, pin_count=3)["status"] == "agreed"
    assert PT.check({3: fin.replace("FIN", "TAB")}, rom, pin_count=3)["status"] == "agreed"


def test_a_tab_row_with_another_name_or_none_confirms_nothing():
    for text in (MB.replace("mb D", "mb S"), MB.replace("mb D mounting base; connected to\n", ""),
                 MB.replace("mb D", "mb DS"), MB + "mb G mounting base\n"):
        assert PT.check({2: text}, MOS, pin_count=5)["status"] != "agreed", text
    for pins in ([("1", "S"), ("2", "S"), ("3", "S"), ("4", "D"), ("5", "G")],
                 [("1", "G"), ("2", "S"), ("3", "S"), ("4", "S"), ("5", "D")], MOS[:4] + [("5", "~{D}")]):
        assert PT.check({2: MB}, pins, pin_count=5)["status"] != "agreed", pins


def test_a_number_the_table_gives_to_a_lead_is_not_the_tab():
    # the read left out the row of lead 5 and called it by the tab's name
    text = MB.replace("mb D", "5 KS Kelvin source\nmb D")
    assert PT.check({2: text}, MOS, pin_count=5)["status"] != "agreed"
    assert PT.check({2: text.replace("5 KS", "5. KS")}, MOS, pin_count=5)["status"] != "agreed"


def test_a_tab_row_under_two_tables_or_two_columns_is_not_this_parts():
    """Own attack, 2026-12-22: each of these confirmed swapped leads or a tab on the other net."""
    other = MB.replace("1 S", "1 G").replace("4 G", "4 S").replace("gate", "x").replace("4 S x", "4 S source")
    assert PT.check({2: MB + other}, MOS, pin_count=5)["status"] != "agreed"
    two = "Pin BD1 BD2\n1 VCC VO\n2 N.C. N.C.\n3 VO VCC\nFIN GND GND\n"
    for names in (("VCC", "N.C.", "VO", "GND"), ("VO", "N.C.", "VCC", "GND")):
        assert PT.check({3: two}, [(str(i + 1), n) for i, n in enumerate(names)], pin_count=3)["status"] != "agreed"
    diode = "Pin BYV32 BYV42\n1 a1 k1\n2 n.c. n.c.\n3 a2 k2\nmb k a\n"
    assert PT.check({3: diode}, [("1", "a1"), ("2", "n.c."), ("3", "a2"), ("4", "k")], pin_count=3)["status"] != "agreed"
    assert PT.check({2: MB.replace("mb D", "5[2] KS Kelvin source\nmb D")}, MOS, pin_count=5)["status"] != "agreed"


def test_other_words_on_the_tab_or_its_number_hold_it():
    """PR review of #480, 2026-12-22: lead 5 printed after the tab's row, on the next page, or a tab on another net."""
    page = "Pin Name Function\n1 VIN Input\n2 EN Enable\n3 GND Ground\n4 FB Feedback\nTAB VOUT Output\n"
    pins = [("1", "VIN"), ("2", "EN"), ("3", "GND"), ("4", "FB"), ("5", "VOUT")]
    ok = lambda pages: PT.check(pages, pins, pin_count=5)["status"] == "agreed"
    assert ok({2: page}) and ok({2: page, 3: "Ordering information\n5 Thermal data\n"})
    for pages in ({2: page + "5 SS Soft start\n"}, {2: page, 3: "Pin Name Function (continued)\n5 SS Soft start\n"},
                  {2: page.replace("TAB", "SS 5 Soft start\nTAB")}, {2: page + "Note: the metal tab is internally connected to GND.\n"},
                  {2: page, 7: "The tab is connected to ground.\n"}, {2: page, 5: page.replace("TAB VOUT Output", "TAB GND Ground")},
                  {2: page.replace("VOUT Output", "VOUT only in the TO-263; GND in the DPAK")},
                  {2: page.replace("VOUT Output", "VOUT XY1235 only")}):
        assert not ok(pages), pages


def test_a_part_with_no_tab_row_keeps_the_plain_checks_words():
    # pin 3 has another name in the table: said so, not that an exposed pad is missing
    text = "Pin Name Description\n1 IN Input\n2 GND Ground\n3 EN Enable\n4 OUT Output\n5 SW Switch\n"
    pins = [("1", "IN"), ("2", "GND"), ("3", "FB"), ("4", "OUT"), ("5", "SW")]
    v = PT.check({1: text}, pins, pin_count=5)
    assert v == PT.check({1: text}, pins, pin_count=5, _ep=False) and "exposed pad" not in v["why"], v


def test_a_tab_no_row_names_stays_held():
    # BAT160C: columns A, C and S with other pinouts, the tab numbered 4 as the leads are
    text = "PINNING\nPIN\nBAT160\nA C S\n1 k1 a1 a1\n2 n.c. n.c. n.c.\n3 k2 a2 k2\n4 a1, a2 k1, k2 k1, a2\n"
    pins = [("1", "a1"), ("2", "n.c."), ("3", "a2"), ("4", "k1, k2")]
    assert PT.check({3: text}, pins, pin_count=4)["status"] != "agreed"


DRV = [("1", "SYNC"), ("2", "EN"), ("3", "VREG"), ("4", "OC"), ("5", "RT"), ("6", "GND"), ("7", "SW"), ("8", "VCC"),
       ("9", "GND")]
PAD_TABLE = ("Table 6-1. Pin Functions\nEN 2 I Enable input.\nGND 6 G Return for the control and power signals.\n"
             "OC 4 I Sets the current limit.\nRT 5 I Frequency setting.\nSW 7 O Switch node.\nSYNC 1 I Clock input.\n"
             "VCC 8 P Supply input.\nVREG 3 O Internal regulated reference.\n"
             "Thermal Pad - Connect this pad to GND pin to provide thermal management for the device.\n")


def test_a_pad_named_as_a_lead_is_no_contradiction_when_the_page_ties_it_to_that_lead():
    v = PT.check({4: PAD_TABLE}, DRV, pin_count=8)
    # no difference, and no confirmation either: an un-numbered pad row alone never confirms a net (review B,
    # 2026-12-06), so the second read of the pinout drawing decides
    assert v["status"] == "unchecked" and not v.get("doubt") and "names 8 of 9 pins" in v["why"], v


def test_a_pad_the_page_does_not_tie_to_the_lead_stays_a_difference():
    for a, b in (("Connect this pad to GND pin", "Leave this pad floating or connect it to GND pin"),
                 ("Connect this pad to GND pin", "Connect this pad to SW pin"),
                 ("Thermal Pad - Connect this pad to GND pin", "The device needs thermal vias")):
        v = PT.check({4: PAD_TABLE.replace(a, b)}, DRV, pin_count=8)
        assert v["status"] == "disagreed", (b, v)


def test_a_wrong_lead_beside_a_tied_pad_is_still_a_difference():
    swap = lambda i, j: [(n, dict(DRV)[{i: j, j: i}.get(n, n)]) for n, _ in DRV]
    for i, j in (("1", "2"), ("6", "7"), ("8", "9"), ("3", "6")):
        assert PT.check({4: PAD_TABLE}, swap(i, j), pin_count=8)["status"] == "disagreed", (i, j)
    assert PT.check({4: PAD_TABLE}, DRV[:8] + [("9", "SW")], pin_count=8)["status"] == "disagreed"
    assert PT.check({4: PAD_TABLE}, DRV[:8] + [("9", "~{GND}")], pin_count=8)["status"] == "disagreed"
    # a lead 9 the table does number is a lead, not the pad
    assert PT.check({4: PAD_TABLE.replace("SW 7 O", "SW 7, 9 O")}, DRV, pin_count=8)["status"] == "disagreed"


def test_the_same_words_on_both_sides_are_no_difference():
    # BCV61: pin 2 'collector TR1' and the drawing's 'collector TR1', beside pin 1's 'collector TR2; base TR1 and TR2'
    pins = [("1", "collector TR2; base TR1 and TR2"), ("2", "collector TR1"), ("3", "emitter TR1"), ("4", "emitter TR2")]
    assert PD.compare("dual", pins, dict(pins)) == []
    swapped = dict(pins, **{"3": "emitter TR2", "4": "emitter TR1"})
    assert [n for n, _, _ in PD.compare("dual", pins, swapped)] == ["3", "4"]
    assert not PD.same_pin("other", "2", "EN", "~{EN}", (["EN", "GND"], ["~{EN}", "GND"]))
    assert not PD.same_pin("other", "2", "", "", (["", "GND"], ["", "GND"]))


def test_two_names_of_one_outline_are_one_package():
    assert PD.same_package("SOT457 (TSOP6)", ["SC-74-6", "", "SC-74-6_1.5x2.9mm_P0.95mm"]) is None
    for title, package in (("SOT457", "SOT-363_SC-70-6"), ("SOT457", "TSSOP-6"), ("SC-88", "SC-74-6"), ("SOT-223", "SOT-23")):
        assert PD.same_package(title, [package]), (title, package)


def test_a_lead_row_anywhere_in_the_tabs_table_is_seen():
    """The read dropped lead 5 and gave its number to the tab: lead 5's row stands after the tab's, or the tab's stands first."""
    head, lead = "Pin Functions\nPin No. Pin Name Pin Function\n", "1 IN Input\n2 SW Switch\n3 OUT Output\n4 FB Feedback\n"
    read = [(str(i + 1), nm) for i, nm in enumerate("IN SW OUT FB GND".split())]
    for body in ("TAB GND Ground\n" + lead + "5 EN Enable\n", lead + "FIN GND Ground\n5 EN Enable\n"):
        for count in (4, 5):
            assert PT.check({2: head + body}, read, pin_count=count)["status"] != "agreed", (body, count)
    for body in ("TAB GND Ground\n" + lead, lead + "TAB GND Ground\n"):
        assert PT.check({2: head + body}, read, pin_count=5)["status"] == "agreed", body


def test_any_line_that_gives_a_name_the_tabs_number_holds_it():
    """Second review round of #480: the number may stand anywhere on the line, or inside a range."""
    page = "Pin Name Function\n1 VIN Input\n2 EN Enable\n3 GND Ground\n4 FB Feedback\nTAB VOUT Output\n"
    pins = [("1", "VIN"), ("2", "EN"), ("3", "GND"), ("4", "FB"), ("5", "VOUT")]
    ok = lambda pages: PT.check(pages, pins, pin_count=5)["status"] == "agreed"
    for line in ("SS Soft start, lead 5", "SS (5) Soft start", "Pin No. 5: SS", "SS/TR Soft start 5", "4-6 NC", "4 to 6 NC",
                 "Tab connected to pin 3", "The backside is connected to GND"):
        for pages in ({2: page + line + "\n"}, {2: page, 3: line + "\n"}):
            assert not ok(pages), pages
    for line in ("Rev. 5", "5.5 V to 40 V VIN range", "Figure 5. Typical application"):
        assert ok({2: page, 3: line + "\n"}), line
