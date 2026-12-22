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
