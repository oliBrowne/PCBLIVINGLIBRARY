"""Pin labels of two words ('SEG D', 'DIG 0': MAX7219) placed by their own numbers in the page's text (pin_drawing.placed_names),
2026-12-23. They were cut to the first word, so eight pins were all SEG. The page is made up."""
from ecadlib import pin_drawing as PD

LEFT = ["DIN", "DIG 0", "GND", "DIG 1"]                     # pins 1 to 4 down, 5 to 8 up the other side
RIGHT = ["CLK", "SEG A", "SEG B", "SEG DP"]
MAP = {str(i + 1): s for i, s in enumerate(LEFT + RIGHT)}
PINS = [(n, s.replace(" ", "_")) for n, s in MAP.items()]


def _word(text, left, y, h=5.0, wide=3.0):
    right = left + wide * len(text)
    return (text, (left + right) / 2, y, left, right, h, tuple((left + wide * k, y - h / 2, left + wide * (k + 1), y + h / 2)
                                                              for k in range(len(text))))


def _page(mapping, gap=2.0, more=()):
    """An eight-pin outline: numbers inside, labels outside, each word of a label a word of its own."""
    out = []
    for k in range(4):
        y = 300 - 14 * k
        for num, x in ((str(k + 1), 200), (str(8 - k), 240)):
            out.append(_word(num, x, y))
            at, words = 0.0, []
            for part in mapping[num].split(" "):
                words.append((part, at))
                at += 3.0 * len(part) + gap
            start = 208 + 40 if x == 240 else 194 - (at - gap)
            out += [_word(part, start + dx, y) for part, dx in words]
    return out + list(more)


def _why(drawn, mapping=MAP, **kw):
    return PD.placed_names(b"", [1], mapping, words_of=lambda data, page: _page(drawn, **kw), dual=True, pins=PINS)


def _swapped(a, b):
    return {**MAP, a: MAP[b], b: MAP[a]}


def test_labels_of_two_words_are_placed_by_their_own_numbers():
    assert _why(MAP) is None


def test_two_of_them_exchanged_on_the_page_are_seen():
    for a, b in (("6", "7"), ("7", "8"), ("2", "4"), ("1", "2"), ("2", "6")):
        assert _why(_swapped(a, b)), (a, b)
        assert _why(MAP, _swapped(a, b)), (a, b)


def test_a_second_word_far_away_or_missing_places_nothing():
    assert _why(MAP, gap=9.0)
    assert _why({**MAP, "6": "SEG", "7": "SEG", "8": "SEG"})


def test_a_second_drawing_with_the_labels_elsewhere_objects():
    other = [(w[0], w[1] + 300, w[2], w[3] + 300, w[4] + 300, w[5], w[6]) for w in _page(_swapped("6", "7"))]
    assert _why(MAP, more=other)


def test_only_labels_that_share_their_first_word_are_joined():
    assert PD.two_word_labels(MAP) == {("DIG", "0"), ("DIG", "1"), ("SEG", "A"), ("SEG", "B"), ("SEG", "DP")}
    assert PD.two_word_labels({"1": "VDD A", "2": "GND", "3": "OUT"}) == set()       # one alone: the word itself tells it apart
    assert PD.two_word_labels({"1": "IN A", "2": "IN A", "3": "OUT B", "4": "OUT C"}) == {("OUT", "B"), ("OUT", "C")}
    assert PD.two_word_labels({"1": "VDD (1)", "2": "VDD (2)"}) == set()
