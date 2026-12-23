"""pin_sources: two pin tables on one page, read from the page's printed lines (2026-12-21).
Run:  python3 -m tests.test_pin_sources_two_tables_1221

The pages the review of 2026-12-09 made up against an earlier reader of the printed lines (UCC27511 / UCC27512, two
drivers in one datasheet): one table under the other, side by side, a type column first, footnote marks. That reader is
gone; pin_sources reads the lines now, and the same pages must stay held: neither the sibling's list nor a mix of both
tables is confirmed. The part's own list is, where the title over its rows names the part. The pages are SYNTHETIC."""
import functools
from ecadlib import pin_sources as PS, pin_text as PT
from tests.fixtures_lite import lite, no_scan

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
@no_scan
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
@no_scan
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
@no_scan
def test_names_matched_by_class_see_the_siblings_table_too(monkeypatch):
    a = "Pin Functions - LDO-A\nNO. NAME DESCRIPTION\n1 IN Input\n2 GND Ground\n3 EN Enable\n4 FB Feedback\n5 OUT Output\n"
    b = a.replace("LDO-A", "LDO-B").replace("1 IN Input", "1 OUT Output").replace("5 OUT Output", "5 IN Input")
    one = [(1, "VI"), (2, "GND"), (3, "EN"), (4, "FB"), (5, "VO")]
    other = [(1, "VO"), (2, "GND"), (3, "EN"), (4, "FB"), (5, "VI")]
    _page(monkeypatch, a)
    assert _status(one, 5) == "agreed"
    _page(monkeypatch, a + b)
    assert _status(one, 5) != "agreed" and _status(other, 5) != "agreed"


def _ldo(title, pin4):
    return f"{title}\nNO. NAME\n1 IN Input\n2 GND Ground\n3 EN Enable\n4 {pin4}\n5 OUT Output\n"


@lite
@no_scan
def test_a_second_table_that_gives_one_pin_another_function_is_a_doubt(monkeypatch):
    fb = [(1, "IN"), (2, "GND"), (3, "EN"), (4, "FB"), (5, "OUT")]
    adj = _ldo("Pin Functions - adjustable", "FB Feedback")
    _page(monkeypatch, adj + "Recommended conditions\n1 V VDD supply\n4 mA load\n4 Submit documentation feedback\n")
    assert _status(fb, 5) == "agreed"                                   # numbers in other text name no pin
    for other in ("BYP Bypass", "NR Noise reduction", "SENSE Sense"):
        for text in (adj + _ldo("Pin Functions - fixed", other), _ldo("Pin Functions - fixed", other) + adj):
            _page(monkeypatch, text)
            assert _status(fb, 5) != "agreed", other


@lite
def test_a_siblings_table_is_seen_past_any_spelling_of_the_type_column(monkeypatch):
    for kind in ("AI/O", "I,", "Analog", "Power/Input", "I/P", "Analog Input"):
        row = "{n} " + kind + " {nm}"
        _page(monkeypatch, _table(R512, "Pin Functions", "NO. TYPE NAME", row) + _table(L511, "UCC27511", "NO. TYPE NAME", row))
        assert _status(R512, 6, "UCC27511DBVR") != "agreed", kind


@lite
@no_scan
def test_a_siblings_table_with_fewer_number_columns_is_seen(monkeypatch):
    balls = ("A1", "A2", "A3", "B1", "B2", "B3")
    wide = "Pin Functions\nNAME BALL NO.\n" + "".join(f"{nm} {b} {n}\n" for (n, nm), b in zip(R512, balls))
    _page(monkeypatch, wide + "NAME NO.\n" + "".join(f"{nm} {n}\n" for n, nm in L511))
    assert _status(R512, 6, "UCC27511DBVR") != "agreed"
    # one table with a dash where the smaller package has no such pin (MCP73831): not a second table
    _page(monkeypatch, "PIN FUNCTION TABLES\nDFN SOT-23-5 Symbol\n1 4 VDD Supply\n2 \u2014 VDD Supply\n3 3 VBAT Battery\n"
                       "4 \u2014 VBAT Battery\n5 1 STAT Status\n6 2 VSS Ground\n8 5 PROG Current\n")
    five = [(1, "STAT"), (2, "VSS"), (3, "VBAT"), (4, "VDD"), (5, "PROG")]
    ask = lambda *package: PS.check_pdf(b"%PDF", five, pin_count=5, package=package, blank=True)["status"]
    assert ask("SOT-23-5") == "agreed" and ask() != "agreed" and ask("DFN-8-1EP_2x3mm") != "agreed"     # (whose column it is)


@lite
@no_scan
def test_a_second_table_in_a_text_that_pypdf_can_read_is_a_doubt_too(monkeypatch):
    monkeypatch.setattr(PT, "page_figures", lambda data, limit=80: [])
    monkeypatch.setattr(PT, "bar_rows", lambda data, pages: {})
    monkeypatch.setattr(PS, "bar_words", lambda data, pages: {p: [] for p in pages})
    monkeypatch.setattr(PS, "visual_lines", lambda data, pages: {})
    adj, fixed = _ldo("Pin Functions - adjustable", "FB Feedback"), _ldo("Pin Functions - fixed", "NR Noise reduction")
    fb = [(1, "IN"), (2, "GND"), (3, "EN"), (4, "FB"), (5, "OUT")]
    for text, ok in ((adj, True), (adj + fixed, False)):
        monkeypatch.setattr(PT, "page_texts", lambda data, limit=80, t=text: {1: "x", 2: t})
        monkeypatch.setattr(PS, "visual_texts", lambda data, limit=80, t=text: {1: "x", 2: t})
        assert (_status(fb, 5) == "agreed") is ok


@lite
@no_scan
def test_a_title_that_begins_with_the_device_names_whose_table_it_is(monkeypatch):
    assert PT._titled_for("UCC27512 Pin Functions") == {"UCC27512"}
    assert PT._titled_for("Table 3. TL071x Pin Description") == {"TL071"}
    assert not PT._titled_for("SOT23 Pin Functions") and not PT._titled_for("See the UCC27512 pin functions for details")
    _page(monkeypatch, "")
    pages = {1: _table(R512, "UCC27512 Pin Functions", "NO. NAME", "{n} {nm}"),
             2: _table(L511, "UCC27511 Pin Functions", "NO. NAME", "{n} {nm}")}
    monkeypatch.setattr(PS, "visual_texts", lambda data, limit=80: pages)
    assert _status(R512, 6, "UCC27511DBVR") != "agreed"
    assert _status(L511, 6, "UCC27511DBVR") == "agreed"


@lite
def test_a_devices_name_does_not_begin_a_longer_number_or_an_unnamed_variant():
    assert PS.device_of(["MCP602", "MCP604"], "MCP6021T-I/SN") is None          # MCP6021 is another family
    assert PS.device_of(["MCP602", "MCP604"], "MCP602T-I/SN") == "MCP602"
    assert PS.device_of(["LM1117", "LM1086"], "LM1117-33DT") == "LM1117"         # the number ended at the hyphen
    assert PS.device_of(["TLV700xx", "TLV702xx"], "TLV70033DDCR") == "TLV700xx"  # the name's own wildcard
    assert PS.device_of(["MCP6001", "MCP6001U"], "MCP6001RT-I/OT") is None      # neither the plain part nor the U
    assert PS.device_of(["MCP6001", "MCP6001U"], "MCP6001T-I/OT") == "MCP6001"   # T: tape and reel
    assert PS.device_of(["MCP6001", "MCP6001U"], "MCP6001UT-I/OT") == "MCP6001U"


@lite
@no_scan
def test_the_release_gate_takes_no_other_packages_column(monkeypatch):
    from ecadlib import librarian as L
    tssop = [("1", "IN1"), ("2", "GND"), ("3", "IN2"), ("4", "OUT2"), ("5", "VCC"), ("6", "OUT1"), ("7", "EN"), ("8", "FLT")]
    vssop = {"IN1": "8", "FLT": "1"}
    text = "Pin Functions\nNAME VSSOP TSSOP\n" + "".join(f"{nm} {vssop.get(nm, n)} {n} I text\n" for n, nm in tssop)
    _page(monkeypatch, "")
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {1: "x", 2: text})
    res = {"symbol": {"pins": [{"num": n, "name": nm} for n, nm in tssop]}, "spec": {"pin_count": 8}, "cross_check": {}}
    job = {"data": b"%PDF", "part": "TPS2052DGKR", "search_package": ""}
    many = '8-TSSOP, 8-MSOP (0.118", 3.00mm Width)'
    for device in ("8-VSSOP", ""):                        # the listing's device package, or none: a case that names
        assert not L.read_confirmed(res, dict(job, search_case=many, search_device=device), ["symbol"])  # two families
    assert L.read_confirmed(res, dict(job, search_case="8-TSSOP", search_device=""), ["symbol"])
    assert L.read_confirmed(res, dict(job, search_case="8-TSSOP", search_device="8-TSSOP"), ["symbol"])

# The printed-lines reader confirms nothing by itself since 2026-12-22 (pin_sources.LINES_CONFIRM). This file tests the
# reader and its guards, so every test here runs with it switched on.
def _lines_on(test):
    @functools.wraps(test)
    def run():
        was, PS.LINES_CONFIRM = PS.LINES_CONFIRM, True
        try:
            test()
        finally:
            PS.LINES_CONFIRM = was
    return run


for _name, _test in list(globals().items()):
    if _name.startswith("test_") and callable(_test) and _test.__module__ == __name__:
        globals()[_name] = _lines_on(_test)
