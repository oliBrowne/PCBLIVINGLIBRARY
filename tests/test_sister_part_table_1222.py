"""A pin table headed only for a sister part (MCP6001R, whose supply pins are the other way round) confirms no symbol of
an MCP6001T-I/OT (2026-12-22): a read that took the sister's table agreed with that table and was released."""
from tests.fixtures_lite import no_scan
from ecadlib import librarian as L, pin_text as PT
from tests.test_pin_sources_1209 import _pdf

MINE = [("1", "VOUT"), ("2", "VSS"), ("3", "VIN+"), ("4", "VIN-"), ("5", "VDD")]
SISTER = [("1", "VOUT"), ("2", "VDD"), ("3", "VIN+"), ("4", "VIN-"), ("5", "VSS")]        # the supplies the other way round
SAYS = {"VOUT": "Output", "VSS": "Negative supply", "VIN+": "Input", "VIN-": "Input", "VDD": "Positive supply"}
SISTER_ROWS = "\n".join(f"{n} {name} {SAYS[name]}" for n, name in SISTER) + "\n"


def _sheet(title, pins):
    rows = [(50, 700, 10, title)]
    for k, (n, name) in enumerate(pins):
        rows += [(50, 668 - 16 * k, 10, n), (100, 668 - 16 * k, 10, name), (180, 668 - 16 * k, 10, SAYS[name])]
    return _pdf([(50, 700, 10, "Operational amplifiers of the MCP600x family")], rows)


def _released(pdf, part, pins):
    res = {"needs_review": [], "symbol": {"pins": [{"num": n, "name": m} for n, m in pins]}, "spec": {"pin_count": 5}}
    return bool(L.read_confirmed(res, {"data": pdf, "part": part}, ["symbol"]))


def test_a_table_headed_for_a_sister_part_alone_releases_no_symbol():
    for title in ("Pin Functions MCP6001R", "TABLE 3-1: MCP6001R SOT-23-5", "MCP6001R"):
        assert not _released(_sheet(title, SISTER), "MCP6001T-I/OT", SISTER), title
        assert _released(_sheet(title, SISTER), "MCP6001RT-I/OT", SISTER), title


def test_a_heading_that_names_the_part_or_no_part_of_the_series_is_no_doubt():
    for title in ("Pin Functions MCP6001", "Pin Functions MCP6001, MCP6001R", "Pin Functions MCP600x", "Pin Functions"):
        assert _released(_sheet(title, MINE), "MCP6001T-I/OT", MINE), title


def test_a_sister_parts_drawing_is_a_doubt():
    texts = {1: "MCP6001R\nSOT-23-5"}
    v = {"status": "agreed", "page": 1, "above": "", "pins": 5}
    assert PT.sister_doubt(texts, v, "MCP6001T-I/OT") and not PT.sister_doubt(texts, v, "MCP6001RT-I/OT")
    assert not PT.sister_doubt(texts, v, None) and not PT.sister_doubt(texts, dict(v, status="unchecked"), "MCP6001T-I/OT")


def test_a_table_headed_for_a_sister_part_confirms_nothing():
    v = PT.check({6: f"Pin Functions MCP6001R\n{SISTER_ROWS}"}, SISTER)
    assert v["status"] == "agreed"
    texts = {6: f"Pin Functions MCP6001R\n{SISTER_ROWS}"}
    assert PT.sister_doubt(texts, v, "MCP6001T-I/OT")
    assert not PT.sister_doubt(texts, v, "MCP6001RT-I/OT")
    fam = {6: f"Pin Functions MCP6001, MCP6001R\n{SISTER_ROWS}"}
    assert not PT.sister_doubt(fam, PT.check(fam, SISTER), "MCP6001T-I/OT")
    x = {6: f"Pin Functions MCP600x\n{SISTER_ROWS}"}
    assert not PT.sister_doubt(x, PT.check(x, SISTER), "MCP6001T-I/OT")
    d = PT.check({1: "MCP6001R\nSOT-23-5"}, SISTER, figures=[(1, "VOUT 1\nVDD 2\nVIN+ 3\nVIN- 4\nVSS 5")])
    assert d["status"] == "agreed" and PT.sister_doubt({1: "MCP6001R\nSOT-23-5"}, d, "MCP6001T-I/OT")


def test_the_sheets_running_header_is_no_tables_heading_when_the_sheet_lists_both_parts():
    """A family's sheet is often headed by one member on every page (test_mcp_evidence_1222: such a sheet stays ready)."""
    both, rows = "Device comparison: TPS62130 3 A  TPS62140 2 A", "1 VIN Input\n2 GND Ground\n3 EN Enable\n"
    pins = [("1", "VIN"), ("2", "GND"), ("3", "EN")]

    def doubt(part, head, first, title="Pin Functions"):
        texts = {1: f"{head}\n{first}", 2: f"{head}\n{title}\n{rows}", 3: f"{head}\nPackage outline"}
        v = PT.check(texts, pins)
        assert v["status"] == "agreed" and v["page"] == 2, v
        return PT.sister_doubt(texts, v, part)
    head = "TPS62140 step-down converter"
    assert doubt("TPS62130RGTR", head, both) is None
    assert "TPS62140" in doubt("TPS62130RGTR", head, "Features")                       # the sheet never lists this part
    assert "TPS62140" in doubt("TPS62130RGTR", head, "TPS62130 3 A\nTPS62140 2 A")     # nor says that it is both's
    assert "TPS62140" in doubt("TPS62130RGTR", head, both, "Pin Functions TPS62140")   # the table's own heading
    assert "TPS62150" in doubt("TPS62130RGTR", head, both, "Pin Functions TPS62150")
    # the part's own number with another letter: a turned pinout is named so
    assert "MCP6001R" in doubt("MCP6001T-I/OT", "MCP6001R op amp", "MCP6001 standard pinout, MCP6001R supplies turned")
    assert doubt("MCP6001T-I/OT", "MCP6001 op amp", "MCP6001 standard pinout, MCP6001R supplies turned") is None
    # a number of another length: the pins a benchmark read for 2ED21824S06J from the 2ED2184 sheet were one short
    assert "2ED2184" in doubt("2ED21824S06J", "2ED2184 (4) S06F (J)", "2ED2184S06F DSO-8  2ED21824S06J DSO-14")


@no_scan
def test_read_confirmed_asks_whose_table_it_is():
    keep = PT.check_pdf, PT.page_texts
    texts = {6: f"Pin Functions MCP6001R\n{SISTER_ROWS}"}
    PT.check_pdf, PT.page_texts = (lambda *a, **k: PT.check(texts, SISTER)), (lambda *a, **k: texts)
    res = {"needs_review": [], "symbol": {"pins": [{"num": n, "name": m} for n, m in SISTER]}, "spec": {"pin_count": 5}}
    try:
        assert not L.read_confirmed(res, {"data": b"x", "part": "MCP6001T-I/OT"}, ["symbol"])
        assert L.read_confirmed(res, {"data": b"x", "part": "MCP6001RT-I/OT"}, ["symbol"])
    finally:
        PT.check_pdf, PT.page_texts = keep


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
