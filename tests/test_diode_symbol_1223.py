"""A single diode's anode and cathode from the lines of its drawing (ecadlib.diode_symbol; BAT54-E3-08, 2026-12-23):
every other drawing than one plain diode between two of the three numbered leads says nothing.
Plain functions: python3 -m tests.run_all test_diode_symbol_1223"""
from ecadlib import diode_symbol as DS
from tests.fixtures_lite import lite

BODY = (60, 495, 145, 532)
LEADS = {"1": (69, 478, 80, 495), "2": (125, 478, 137, 495), "3": (97, 532, 109, 550)}
BAR, TRI = [(97, 526), (108, 526)], [(102.5, 526), (97, 514), (108, 514), (102.5, 526)]
WIRE = [(102.5, 532), (102.5, 507), (74, 507), (74, 495)]


def box(r):
    l, b, r, t = r
    return ([(l, b), (r, b), (r, t), (l, t), (l, b)], True, False, False)


def line(*pts, closed=False, curved=False, filled=False):
    return (list(pts), closed, curved, filled)


def ask(*shapes, part="XY54-E3-08", name="XY54", leads=LEADS, numbers=None):
    words = [(n, (q[0] + q[2]) / 2, (q[1] + q[3]) / 2, q[0] + 3, q[2] - 3, 7.0) for n, q in (numbers or leads).items()]
    words.append((name, 103, 560, 88, 118, 7.0))
    return DS.single_diode([box(BODY), *map(box, leads.values()), *shapes], words, part)


PLAIN = (line(*BAR), line(*TRI), line(*WIRE))


def test_the_plain_diode():
    assert ask(*PLAIN) == {"1": "A", "2": "NC", "3": "K"}
    assert ask(line(*BAR), line(*TRI), *[line(a, b) for a, b in zip(WIRE, WIRE[1:])]) == {"1": "A", "2": "NC", "3": "K"}


def test_a_diode_the_other_way_round_or_to_the_other_lead():
    turned = [(102.5, 514), (97, 526), (108, 526), (102.5, 514)]
    assert ask(line((97, 514), (108, 514)), line(*turned), line(*WIRE)) == {"1": "K", "2": "NC", "3": "A"}
    other = [(102.5, 532), (102.5, 507), (131, 507), (131, 495)]
    assert ask(line(*BAR), line(*TRI), line(*other)) == {"1": "NC", "2": "A", "3": "K"}


def test_anything_else_drawn_in_the_outline_says_nothing():
    dot = line((102, 507), (103, 508), (104, 507), curved=True, filled=True)
    for more in (line(*TRI), line((102.5, 507), (131, 507), (131, 495)), line((131, 495), (131, 500)), dot, line((97, 526), (97, 529)),
                 line((110, 520), (116, 524)), box((112, 505, 120, 512)), line((90, 515), (150, 515))):
        assert ask(*PLAIN, more) is None, more
    assert ask(line(*TRI), line(*WIRE)) is None                                    # no bar: an arrow head
    assert ask(line(*BAR), line(*TRI), line(*WIRE[:3])) is None                    # the wire ends nowhere
    assert ask(line((97, 514), (108, 514)), line(*TRI), line(*WIRE)) is None       # the bar at the base


def test_whose_drawing_it_is():
    for name in ("XY54C", "XY5", "XY54 XY54A", "Top view"):
        assert ask(*PLAIN, name=name) is None, name
    for part in ("XY54-04", "XY54-05-E3-08", "XY54-06-HE3-08", "XY54\u201104", "XY54_04", "XY54/04", "XY54 04", "XY54W-E3-08"):       # (two diodes: BAS40-04)
        assert ask(*PLAIN, part=part) is None, part
    assert ask(*PLAIN, part="XY54") == ask(*PLAIN, part="XY54-HE3_A-08") == {"1": "A", "2": "NC", "3": "K"}
    assert DS._sister(["XY54, XY54-E3 and XY54C"], "XY54-E3-08") and DS._sister(["XY54 \u2013 E3"], "XY54-E3-08")
    assert not DS._sister(["XY54-E3-08 XY54-HE3_A-08"], "XY54-E3-08")
    assert ask(*PLAIN, part="XY54C-E3-08") is None and ask(*PLAIN, part="XY54C") is None


def test_a_mirrored_or_turned_numbering_is_not_read():
    swap = {"1": LEADS["2"], "2": LEADS["1"], "3": LEADS["3"]}
    assert ask(*PLAIN, numbers=swap) is None
    assert ask(*PLAIN, numbers={"3": LEADS["1"], "2": LEADS["2"], "1": LEADS["3"]}) is None


@lite
def test_a_sheet_with_reversed_versions_proves_no_drawing(monkeypatch):
    from ecadlib import pin_drawing as PD, pin_text as PT
    pages = {}
    words = [(n, 0, 0, 0, 0, 7.0) for n in "123"]
    monkeypatch.setattr(PT, "page_texts", lambda data: pages)
    monkeypatch.setattr(PT, "_named_doubt", lambda *a: None)
    monkeypatch.setattr(PD, "page_words", lambda data, page: words)
    monkeypatch.setattr(DS, "page_paths", lambda data, page: [])
    monkeypatch.setattr(DS, "single_diode", lambda *a: {"1": "A", "2": "NC", "3": "K"})
    pins = [("1", "A"), ("2", "NC"), ("3", "K")]
    for text, good in (("Reverse voltage 30 V", True), ("suffix R: reverse polarity", False), ("Reversed pinout: XY54R", False)):
        pages[1] = text
        assert bool(DS.check(b"", pins, "XY54")) is good, text
