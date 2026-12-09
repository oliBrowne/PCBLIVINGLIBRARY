"""pin_text after the independent review of the 'read fails' pin-table rules (2026-12-09).
Run:  python3 -m tests.test_pin_text_review_1209

The review made up pages on which the new rules of 2026-12-07 confirmed a pin list that was not the part's. Each
finding has its pages here, and they must stay held:
  2  a numbered legend ('1.Gate 2.Source 3.Drain') confirmed another package's order, an applications list, a note.
     No part of the 998-part replay was released through a legend, so legends are not read any more.
"""
from ecadlib import pin_text as PT


def _status(text, pins, **k):
    return PT.check({1: text} if isinstance(text, str) else text, pins, **k)["status"]


# ---- 2: a numbered legend is not read ---------------------------------------------------------------------------------

GSD = [(1, "Gate"), (2, "Source"), (3, "Drain")]
LEGENDS = [
    # (what, page text or {page: text}, the pin list the legend would confirm)
    ("a legend beside a drawing", "SSM3K15AMFV\nDrain current DC ID 100 mA\n1.Gate\n2.Source\n3.Drain\nVESM\n", GSD),
    ("a legend with a colon", "VEML7700\n1: SCL\n2: V DD\n3: GND\n4: SDA\nFEATURES\n",
     [(1, "SCL"), (2, "VDD"), (3, "GND"), (4, "SDA")]),
    ("one line", "TO-92\n1. EMITTER 2. BASE 3. COLLECTOR\n", [(1, "E"), (2, "B"), (3, "C")]),
    # another package's legend in a family sheet: the SOT-23 part read in the TO-92 order
    ("another package's legend", "2N3904 / MMBT3904 NPN General Purpose Amplifier\n2N3904\nTO-92\n"
     "1. Emitter 2. Base 3. Collector\nMMBT3904\nSOT-23\nC\nB\nE\n", [(1, "E"), (2, "B"), (3, "C")]),
    ("a legend under a sibling's name", "BSS84 (P-channel)\n1. Gate 2. Source 3. Drain\nBSS138 (N-channel): see page 4\n", GSD),
    # a table of the page, or of the next page, gives the gate another pin
    ("a table with footnote marks contradicts", "1.Gate\n2.Source\n3.Drain\nPin Description\nGate (1) 2\nSource (1) 1\nDrain (1) 3\n", GSD),
    ("a table with a type column contradicts", "1.Gate\n2.Source\n3.Drain\nPin Description\nGate input 2\nSource power 1\nDrain power 3\n", GSD),
    ("the next page's table contradicts", {1: "1.Gate\n2.Source\n3.Drain\n", 2: "Pin Symbol Description\n1 S source\n2 G gate\n3 D drain\n"}, GSD),
    # numbered lists that are no pinout
    ("an applications list", "Typical Application\n1. Input capacitor\n2. Output capacitor\n3. Feedback resistor\n",
     [(1, "Input capacitor"), (2, "Output capacitor"), (3, "Feedback resistor")]),
    ("ordering notes", "Ordering Information\n1. Tape and reel\n2. Tube\n", [(1, "Tape and reel"), (2, "Tube")]),
    ("a test circuit's terminals", "Figure 5. Test circuit\n1: VIN\n2: GND\n3: VOUT\n", [(1, "VIN"), (2, "GND"), (3, "VOUT")]),
    ("a timing note", "Timing diagram\n1: SCL 2: SDA\n", [(1, "SCL"), (2, "SDA")]),
    ("notes", "Notes:\n1. VCC\n2. GND\n", [(1, "VCC"), (2, "GND")]),
    ("a table of contents", "1. Features\n2. Applications\n3. Description\n", [(1, "Features"), (2, "Applications"), (3, "Description")]),
    ("a connector's legend", "1: VBUS 2: D- 3: D+ 4: ID 5: GND\n", [(1, "VBUS"), (2, "D-"), (3, "D+"), (4, "ID"), (5, "GND")]),
    # an outline's list of styles, wherever 'STYLE n' stands
    ("a style list", "STYLE 21:\nPIN\n1. GATE\n2. SOURCE\n3. DRAIN\n", [(1, "G"), (2, "S"), (3, "D")]),
    ("a style list under NOTES", "STYLE 6:\nNOTES:\n1. BASE\n2. EMITTER\n3. COLLECTOR\n", [(1, "B"), (2, "E"), (3, "C")]),
    ("a style list under a caption", "Style 1\nMarking diagram\n1. Base\n2. Emitter\n3. Collector\n", [(1, "B"), (2, "E"), (3, "C")]),
]


def test_a_numbered_legend_confirms_nothing():
    for what, text, pins in LEGENDS:
        v = PT.check({1: text} if isinstance(text, str) else text, pins, pin_count=len(pins), blank=True)
        assert v["status"] != "agreed", (what, v)
    # a legend's lines are no rows at all
    for text in ("1.Gate\n2.Source\n3.Drain\n", "1: SCL\n2: V DD\n3: GND\n4: SDA\n", "1. EMITTER 2. BASE 3. COLLECTOR\n",
                 "1: VBUS 2: D- 3: D+ 4: ID 5: GND\n"):
        assert not PT._rows(text), (text, PT._rows(text))


def test_a_legend_gives_no_pin_order():
    # what a transistor's release rests on (librarian.pin_order): a legend settles no order, with or without a package
    one = {1: "2N3904\nNPN General Purpose Amplifier\nTO-92\n1. EMITTER 2. BASE 3. COLLECTOR\n"}
    assert PT.pin_orders(one, "BEC") == []
    for land in ("TO-92_Inline", "SOT-23"):
        doubts = []
        assert PT.pin_orders(one, "BEC", package=(land,), doubts=doubts) == []
    assert PT.pin_orders({1: "SSM3K15AMFV\n1.Gate\n2.Source\n3.Drain\nVESM\n"}, "GSD") == []


def test_a_table_beside_a_legend_is_still_read():
    # the legend's lines are no rows; the table's are
    page = "1.Gate\n2.Source\n3.Drain\nPin Symbol Description\n1 S source\n2 G gate\n3 D drain\n"
    assert all(c[1] in ("S", "G", "D") for c, _ in PT._rows(page)), PT._rows(page)
    assert _status(page, GSD, pin_count=3, blank=True) != "agreed"
    assert _status(page, [(1, "S"), (2, "G"), (3, "D")], pin_count=3, blank=True) == "agreed"
    assert not hasattr(PT, "_legends") and not hasattr(PT, "_legend_items")


if __name__ == "__main__":
    import sys
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok   ", name)
            except Exception as e:                      # noqa: BLE001
                failed += 1
                print("FAIL ", name, repr(e)[:300])
    sys.exit(1 if failed else 0)
