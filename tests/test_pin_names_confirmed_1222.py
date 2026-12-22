"""Right parts held because nothing separate confirmed their pin names, though the maker's own page says them
(2026-12-22). The page texts are short stand-ins, not the PDFs'."""
from ecadlib import pin_text as PT

MOS = [("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D")]
MB = ("Table 2. Pinning information\nPin Symbol Description Simplified outline\n1 S source\n2 S source\n3 S source\n"
      "4 G gate\nmb D mounting base; connected to\ndrain\n6. Ordering information\n")


def test_a_mounting_base_row_confirms_the_tab_by_its_name():
    # Nexperia counts the mounting base among the package's pins (SOT669: 5) and prints it as 'mb'
    v = PT.check({2: MB}, MOS, pin_count=5)
    assert v["status"] == "agreed" and v["pins"] == 5, v
    assert PT.check({2: MB}, MOS, pin_count=4)["status"] == "agreed"
    fin = "Pin No. Pin Name Pin Function\n1 Vcc Power Supply Pin\n2 N.C. No Connection\n3 Vo Output Pin\nFIN GND GND\n"
    rom = [("1", "Vcc"), ("2", "N.C."), ("3", "Vo"), ("4", "GND")]
    assert PT.check({3: fin}, rom, pin_count=3)["status"] == "agreed"
    assert PT.check({3: fin.replace("FIN", "TAB")}, rom, pin_count=3)["status"] == "agreed"


def test_a_tab_row_with_another_name_or_none_confirms_nothing():
    for text in (MB.replace("mb D", "mb S"), MB.replace("mb D mounting base; connected to\n", ""),
                 MB.replace("mb D", "mb DS"), MB + "mb G mounting base\n"):
        assert PT.check({2: text}, MOS, pin_count=5)["status"] != "agreed", text
    for pins in ([("1", "S"), ("2", "S"), ("3", "S"), ("4", "D"), ("5", "G")],
                 [("1", "G"), ("2", "S"), ("3", "S"), ("4", "S"), ("5", "D")]):
        assert PT.check({2: MB}, pins, pin_count=5)["status"] != "agreed", pins


def test_a_number_the_table_gives_to_a_lead_is_not_the_tab():
    # the read left out the row of lead 5 and called it by the tab's name
    text = MB.replace("mb D", "5 KS Kelvin source\nmb D")
    assert PT.check({2: text}, MOS, pin_count=5)["status"] != "agreed"
    assert PT.check({2: text.replace("5 KS", "5. KS")}, MOS, pin_count=5)["status"] != "agreed"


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
    assert v["status"] == "agreed" and v["pins"] == 9, v


def test_a_pad_the_page_does_not_tie_to_the_lead_stays_a_difference():
    for a, b in (("Connect this pad to GND pin", "Leave this pad floating or connect it to GND pin"),
                 ("Connect this pad to GND pin", "Connect this pad to SW pin"),
                 ("Thermal Pad - Connect this pad to GND pin", "The device needs thermal vias")):
        v = PT.check({4: PAD_TABLE.replace(a, b)}, DRV, pin_count=8)
        assert v["status"] == "disagreed", (b, v)


def test_a_wrong_lead_beside_a_tied_pad_is_still_a_difference():
    swap = lambda i, j: [(n, dict(DRV)[{i: j, j: i}.get(n, n)]) for n, _ in DRV]
    for i, j in (("1", "2"), ("6", "7"), ("8", "9"), ("3", "6")):
        assert PT.check({4: PAD_TABLE}, swap(i, j), pin_count=8)["status"] != "agreed", (i, j)
    assert PT.check({4: PAD_TABLE}, DRV[:8] + [("9", "SW")], pin_count=8)["status"] == "disagreed"
    # a lead 9 the table does number is a lead, not the pad
    assert PT.check({4: PAD_TABLE.replace("SW 7 O", "SW 7, 9 O")}, DRV, pin_count=8)["status"] != "agreed"
