"""A power package's tab counted one way in the first read and another in the second is one part, and no reason to ask a
person whether the PDF is this part's (LM317DCYR, STN1NF20 in SOT-223, BUK9Y4R4-40E in LFPAK56: 998 replay 2026-12-22)."""
import copy

from ecadlib import crosscheck as CC
from ecadlib import librarian as L
from ecadlib import stdparts as SP
from tests.test_stdparts_tab_package_1023 import AP1117, IRFS4115, IRFS_PINS, PSMN5R2

SOT223 = dict(copy.deepcopy(AP1117), name="SOT-223", pin_count=4)
SOT223["tab"]["number"] = 4
LM317 = [("1", "ADJUST"), ("2", "OUTPUT"), ("3", "INPUT"), ("4", "OUTPUT")]
BUK = [("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D")]


def lines(c):
    return [f"cross-check agreed once a difference was set aside: {t}; check it on the drawing" for t in c.get("tie_breaks") or []]


def settle(first, second, pins, other):
    c = CC.against_read(CC.critical(first), CC.critical(second), pins, other)
    c.update(source="second read", against="second read (m)")
    return CC._settle_tab([c], first, pins), c


def test_a_sot223_tab_keeps_the_number_the_drawing_gives_it():
    assert SP.identify_tab(SOT223, LM317)[0] == "SOT-223"                         # pads 1 2 3 4
    assert SP.identify_tab(AP1117, LM317[:3])[0] == "SOT-223-3_TabPin2"           # pads 1 2 3 2


def test_a_tab_called_mb_is_the_tab():
    second = [(n if n != "5" else "mb", x) for n, x in BUK]
    name, c = settle(PSMN5R2, dict(PSMN5R2, pin_count=4), BUK, second)
    assert c["status"] == "agreed" and "pin_names" in c["agreed"], c
    for other in ([*second[:4], ("mb", "S")], [*second[:4], ("6", "D")], [*second[:3], ("mb", "D")],
                  [("1", "G"), *second[1:3], ("4", "S"), ("mb", "D")]):
        name, c = settle(PSMN5R2, dict(PSMN5R2, pin_count=4), BUK, other)
        assert name is None and c["status"] == "disagreed", (other, c)


def test_how_the_tab_is_counted_is_no_doubt_about_the_part():
    second = [(n if n != "5" else "mb", x) for n, x in BUK]
    for first, over, pins, other in ((PSMN5R2, {"pin_count": 4}, BUK, second), (SOT223, {"pin_count": 3}, LM317, LM317)):
        said = lines(settle(first, dict(first, **over), pins, other)[1])
        assert said and all(L.WORD_ONLY.fullmatch(t) for t in said), said
    # the tab as an exposed pad with the body turned, or under another number: a person still looks
    odd = dict(IRFS4115, tab=None, pin_positions=None, body_length=IRFS4115["body_width"], body_width=IRFS4115["body_length"],
               exposed_pad={k: {"min": v, "nom": v, "max": v} for k, v in (("length", 6.86), ("width", 6.22))})
    said = lines(settle(IRFS4115, {k: v for k, v in odd.items() if v}, IRFS_PINS, IRFS_PINS + [("4", "D")])[1])
    assert said and not all(L.WORD_ONLY.fullmatch(t) for t in said), said
    for t in ("pin count 4 vs 3: something else", "pin count 4 vs 3: only how the tab is counted differs, and the read gives "
              "the maker's land for the leads and the tab, so the footprint is built from that land"):
        assert not L.WORD_ONLY.fullmatch(f"cross-check agreed once a difference was set aside: {t}; check it on the drawing")


# ------------------------------------------------------------ the table says TAB, only the drawing numbers it
SHEET = """5 Pin Configuration and Functions
OUTPUT 4
Figure 5-1. DCY Package, 4-Pin SOT-223 (Top View)
Pin Functions, Metal Can Packages
NAME TO-220 (Legacy Chip) TO-263 SOT-223
ADJUST 1 1 1 I Output voltage adjustment pin. Connect to a resistor divider.
INPUT 3 3 3 I Input voltage pin for the regulator.
OUTPUT 2, TAB 2, TAB 2, TAB O Output voltage pin for the regulator."""


def _table(text, pins=LM317):
    from ecadlib import pin_sources as PS
    from tests.test_datasheet_reading_1019 import _placed_pdf
    pdf = _placed_pdf([(40, 800 - 14 * i, ln) for i, ln in enumerate(text.splitlines())])
    return PS.check_pdf(pdf, pins, pin_count=4, part="XM317DCYR", package=("SOT-223-4",), blank=True)


def test_a_tab_every_column_calls_tab_needs_no_column():
    assert _table(SHEET)["status"] == "agreed"
    import itertools
    for q in set(itertools.permutations([nm for _, nm in LM317])) - {tuple(nm for _, nm in LM317)}:
        assert _table(SHEET, list(zip("1234", q)))["status"] != "agreed", q


def test_columns_that_differ_still_wait():
    for old, new in (("ADJUST 1 1 1", "ADJUST 1 3 1"), ("INPUT 3 3 3", "INPUT 3 1 3"), ("OUTPUT 2, TAB 2, TAB 2, TAB", "OUTPUT 2, TAB 2, TAB 2"),
                     ("OUTPUT 2, TAB 2, TAB 2, TAB", "OUTPUT 2 2 2"), ("OUTPUT 2, TAB 2, TAB 2, TAB", "OUTPUT 2, TAB 3, TAB 2, TAB"),
                     ("ADJUST 1 1 1", "ADJUST 1 - 1")):
        assert old in SHEET
        assert _table(SHEET.replace(old, new))["status"] != "agreed", new
