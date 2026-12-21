"""pin_sources: two pin tables on one page, read from the page's printed lines (2026-12-21).
Run:  python3 -m tests.test_pin_sources_two_tables_1221

The pages the review of 2026-12-09 made up against an earlier reader of the printed lines (UCC27511 / UCC27512, two
drivers in one datasheet): one table under the other, side by side, a type column first, footnote marks. That reader is
gone; pin_sources reads the lines now, and the same pages must stay held: neither the sibling's list nor a mix of both
tables is confirmed. The part's own list is, where the title over its rows names the part. The pages are SYNTHETIC."""
from ecadlib import pin_sources as PS, pin_text as PT
from tests.fixtures_lite import lite

L511 = [(1, "VDD"), (2, "OUTH"), (3, "OUTL"), (4, "GND"), (5, "IN-"), (6, "IN+")]       # UCC27511

R512 = [(1, "IN+"), (2, "GND"), (3, "VDD"), (4, "OUT"), (5, "GND"), (6, "IN-")]         # UCC27512, its sibling

MIXED = [(1, "IN+"), (2, "OUTH"), (3, "VDD"), (4, "GND"), (5, "GND"), (6, "IN+")]       # rows of both


GARBLED = {1: "x\n", 2: "Pin Functions\nVDD\nIN+\nIN\nGND\nOUT\nEN\nFB\n"}               # as pypdf hands the table over


def _table(rows, title="Pin Functions", head="NO. NAME I/O", row="{n} {nm} {io}"):
    io = {"VDD": "P", "GND": "G", "OUTH": "O", "OUTL": "O", "OUT": "O"}
    return f"{title}\n{head}\n" + "".join(row.format(n=n, nm=nm, io=io.get(nm, "I")) + "\n" for n, nm in rows)


def _beside(left, right, row="{n} {nm} {io}", title="Pin Functions - UCC27511 Pin Functions - UCC27512"):
    a, b = _table(left, "", "", row).split("\n")[2:-1], _table(right, "", "", row).split("\n")[2:-1]
    return f"{title}\nNO. NAME I/O NO. NAME I/O\n" + "".join(f"{x} {y}\n" for x, y in zip(a, b))

S511, S512 = _table(L511, "Pin Functions - UCC27511"), _table(R512, "Pin Functions - UCC27512")
TWO_TABLES = [
    ("one under the other", S511 + S512),
    ("one under the other, no device in the titles", _table(L511) + _table(R512)),
    ("a type column before the names", _table(L511, "Pin Functions - UCC27511", "NO. I/O NAME", "{n} {io} {nm}")
     + _table(R512, "Pin Functions - UCC27512", "NO. I/O NAME", "{n} {io} {nm}")),
    ("name first, a footnote's mark after the sibling's names", _table(L511, "Pin Functions - UCC27511", "NAME NO. I/O", "{nm} {n} {io}")
     + _table(R512, "Pin Functions - UCC27512", "NAME NO. I/O", "{nm} (1) {n} {io}")),
    ("a footnote's mark after the sibling's names", S511 + _table(R512, "Pin Functions - UCC27512", row="{n} {nm} (1) {io}")),
    ("a dash column before the sibling's names", S511 + _table(R512, "Pin Functions - UCC27512", row="{n} - {nm} {io}")),
    ("two devices' rows under one heading", "Pin Functions\nNO. NAME I/O\nUCC27511\n" + "".join(_table(L511).splitlines(True)[2:])
     + "UCC27512\n" + "".join(_table(R512).splitlines(True)[2:])),
    ("side by side", _beside(L511, R512)),
    ("side by side, a type column before the names", _beside(L511, R512, "{n} {io} {nm}")),
    ("side by side, name first", _beside(L511, R512, "{nm} {n} {io}")),
    ("side by side, a number and a name only", _beside(L511, R512, "{n} {nm}", "Pin Functions Pin Functions")),
    ("side by side, name first, a footnote's mark", _beside(L511, R512, "{nm} (1) {n} {io}")),
]


def _page(monkeypatch, text):
    monkeypatch.setattr(PT, "page_figures", lambda data, limit=80: [])
    monkeypatch.setattr(PT, "bar_rows", lambda data, pages: {})
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: GARBLED)
    monkeypatch.setattr(PS, "visual_lines", lambda data, pages: {})
    monkeypatch.setattr(PS, "visual_bars", lambda data, pages: {})
    monkeypatch.setattr(PS, "bar_words", lambda data, pages: {p: [] for p in pages})   # read, and no bar drawn
    monkeypatch.setattr(PS, "visual_texts", lambda data, limit=80: {1: "x", 2: text})


def _status(pins, count, part=None):
    return PS.check_pdf(b"%PDF", pins, pin_count=count, part=part, blank=True)["status"]


@lite
def test_a_siblings_table_beside_or_under_the_parts_own_confirms_neither_list(monkeypatch):
    _page(monkeypatch, S511)
    assert _status(L511, 6) == "agreed" and _status(R512, 6) != "agreed"                # the control: one table
    for what, text in TWO_TABLES:
        _page(monkeypatch, text)
        for part in (None, "UCC27511DBVR"):
            assert _status(R512, 6, part) != "agreed", (what, part)
            assert _status(MIXED, 6, part) != "agreed", (what, part)
        assert _status(L511, 6) != "agreed", what                                     # which device is not known


@lite
def test_a_pin_the_second_table_calls_not_connected_is_a_doubt(monkeypatch):
    fixed = "Pin Functions - fixed\nNO. NAME\n1 IN Input\n2 GND Ground\n3 EN Enable\n4 NC Not connected\n5 OUT Output\n"
    adj = fixed.replace("fixed", "adjustable").replace("4 NC Not connected", "4 FB Feedback")
    with_fb = [(1, "IN"), (2, "GND"), (3, "EN"), (4, "FB"), (5, "OUT")]
    _page(monkeypatch, adj)
    assert _status(with_fb, 5) == "agreed"
    for text in (fixed + adj, adj + fixed):
        _page(monkeypatch, text)
        assert _status(with_fb, 5) != "agreed", text


@lite
def test_names_matched_by_class_see_the_siblings_table_too(monkeypatch):
    a = "Pin Functions - LDO-A\nNO. NAME DESCRIPTION\n1 IN Input\n2 GND Ground\n3 EN Enable\n4 FB Feedback\n5 OUT Output\n"
    b = a.replace("LDO-A", "LDO-B").replace("1 IN Input", "1 OUT Output").replace("5 OUT Output", "5 IN Input")
    one = [(1, "VI"), (2, "GND"), (3, "EN"), (4, "FB"), (5, "VO")]
    other = [(1, "VO"), (2, "GND"), (3, "EN"), (4, "FB"), (5, "VI")]
    _page(monkeypatch, a)
    assert _status(one, 5) == "agreed"
    _page(monkeypatch, a + b)
    assert _status(one, 5) != "agreed" and _status(other, 5) != "agreed"
