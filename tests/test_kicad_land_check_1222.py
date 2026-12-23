"""A KiCad footprint picked by its name is held against the maker's own drawing before the part is released (Oliver
2026-12-22). What an answer of drawing_check means for the release, and which footprints are asked about.
Plain functions: python3 -m tests.run_all test_kicad_land_check_1222"""
import json
import pathlib
import tempfile

from ecadlib import datasheet as D, drawing_check as DC, drawing_read as DR, kicad_land_check as KL, librarian as L, messages as M
from tests.fixtures_lite import lite

QFN = "kicad:Package_DFN_QFN:QFN-28-1EP_5x5mm_P0.5mm_EP3.35x3.35mm"


def _st(src=QFN, **kw):
    return {"symbol": {"source": "kicad:Interface_USB:CP2102N-Axx-xQFN28"}, "verify": [], "review": [], "tried": [],
            "footprint": {"source": src, "kicad_mod": "land.kicad_mod"}, "found": {}, **kw}


class _Run(L.Run):
    """Only what kicad_land_drawn needs; `drawings` is what the reader hands over (a list, a verdict or an error)."""
    def __init__(self, drawings):
        self.out = pathlib.Path(tempfile.mkdtemp())
        (self.out / "land.kicad_mod").write_text('(footprint "x" (pad "1" smd rect (at 0 0) (size 1 1)))', encoding="utf-8")
        self.drawings, self.asked, self.rules, self.sources = drawings, 0, None, ["kicad", "datasheet"]

    def maker_drawings(self, *a):
        self.asked += 1
        if isinstance(self.drawings, Exception):
            raise self.drawings
        return self.drawings


SEEN = {"status": "read", "why": "", "lands": [], "outlines": []}


def _looked(monkeypatch, verdict, st=None, drawings=SEEN):
    monkeypatch.setattr(DC, "verdict", lambda pads, ds, named=False, bare=0: verdict)
    run, st = _Run(drawings), st or _st()
    run.kicad_land_drawn(st, {"name": "CP2102N-A02-GQFN28", "parameters": []}, {}, {})
    return st, run


@lite
def test_the_makers_copper_or_leads_on_their_pads_release(monkeypatch):
    for status in ("maker", "leads"):
        st, _ = _looked(monkeypatch, {"status": status, "why": [], "page": 40})
        assert st["land_check"]["result"] == KL.FITS and not st["verify"]
        assert "page 40" in st["tried"][-1]


@lite
def test_a_lead_off_its_pad_holds(monkeypatch):
    st, _ = _looked(monkeypatch, {"status": "differs", "why": ["the drawing shows 6 pads, the footprint has 7"], "page": 3})
    assert len(st["verify"]) == 1 and st["verify"][0].startswith("footprint: KiCad's QFN-28") and "has 7" in st["verify"][0]


@lite
def test_another_printed_land_and_leads_not_shown_to_fit_holds(monkeypatch):
    # ABLS-16.000MHZ on KiCad's HC49-SD: pads 5.59 mm printed, 4.5 mm built, and the lead check open
    st, _ = _looked(monkeypatch, {"status": "unproven", "land": "differs", "why": ["pad_size 5.588 mm in the drawing, 4.5 mm"]})
    assert st["verify"] and st["land_check"]["result"] == KL.HELD
    for off, held in ((0.1, False), (KL.FAR + .01, True), (None, True)):
        st, _ = _looked(monkeypatch, {"status": "unproven", "land": "differs", "off": off, "why": ["inner 0.7 mm in the drawing"]})
        assert bool(st["verify"]) is held, off


@lite
def test_nothing_to_compare_releases_and_says_so(monkeypatch):
    from ecadlib import release_check as RC
    for v in ({"status": "none", "why": ["no AI key to read the drawing with"]}, {"status": "unproven", "why": ["the leads' width"]}):
        st, _ = _looked(monkeypatch, v)
        assert not st["verify"] and st["land_check"]["result"] == KL.NOTED
        warns = RC._check_item({"name": "x", "librarian": {"land_check": st["land_check"]}})[1]
        assert any("was not compared with the maker's drawing" in w for w in warns), warns


@lite
def test_a_check_that_breaks_or_waits_never_passes(monkeypatch):
    for got in (ValueError("odd"), D.AssistantPending("waiting for your assistant to read the package drawing: x")):
        st, _ = _looked(monkeypatch, None, drawings=got)
        assert st["verify"], got
    st, _ = _looked(monkeypatch, {"status": "new word"})
    assert st["verify"]


@lite
def test_a_standard_package_from_the_built_in_table_is_judged_the_same_and_not_called_kicads(monkeypatch):
    src = "standard:Package_TO_SOT_SMD:SOT-23"
    for v, held in (({"status": "leads", "why": []}, False), ({"status": "none", "why": ["no drawing"]}, False),
                    ({"status": "differs", "why": ["the drawing shows 4 pads, the footprint has 3"]}, True),
                    ({"status": "waiting", "why": ["your assistant"]}, True), ({"status": "new word"}, True),
                    ({"status": "unproven", "land": "differs", "off": 0.1, "why": ["x"]}, False),
                    ({"status": "unproven", "land": "differs", "off": 0.5, "why": ["x"]}, True)):
        st, _ = _looked(monkeypatch, v, _st(src))
        assert bool(st["verify"]) is held, v
        assert "KiCad's" not in st["land_check"]["why"] and "SOT-23" in st["land_check"]["why"], st["land_check"]
        if held:
            assert M.explain(st["verify"][0])["code"] in ("librarian.kicad_land_differs", "librarian.kicad_land_waits")


@lite
def test_which_footprints_are_asked_about(monkeypatch):
    ok = {"status": "leads", "why": []}
    for src, asked in ((QFN, 1), ("kicad:RF_Module:ESP32-S3-WROOM-1", 1), ("kicad:Capacitor_SMD:CP_Elec_6.3x5.9", 1),
                       ("kicad:Capacitor_SMD:C_0603_1608Metric", 0), ("kicad:TestPoint:TestPoint_Pad_D1.0mm", 0),
                       ("datasheet:https://x/y.pdf", 1), ("standard:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", 1),
                       ("standard:Capacitor_Tantalum_SMD:CP_EIA-7343-31_Kemet-D", 1),
                       ("standard:LED_SMD:LED_0603_1608Metric", 0), ("standard:Fuse:Fuse_1812_4532Metric", 0),
                       ("local:mine:SOT-23", 0), ("easyeda:C1234", 0)):
        assert _looked(monkeypatch, ok, _st(src))[1].asked == asked, src
    held = _st(verify=["symbol: something else to settle"])
    assert _looked(monkeypatch, ok, held)[1].asked == 0 and len(held["verify"]) == 1   # no read bought for a held part


@lite
def test_pads_built_from_a_read_need_the_drawing(monkeypatch):
    """Two reads with the same mistake agree with each other: only the maker's drawing releases their pads."""
    src = "datasheet:https://x/y.pdf"
    for v, ok in (({"status": "maker", "land": "agrees", "page": 3, "own": True}, True),
                  ({"status": "leads", "land": None, "own": True}, True),
                  ({"status": "maker", "land": "agrees"}, False), ({"status": "leads", "land": None, "own": False}, False),
                  ({"status": "leads", "land": "differs"}, False), ({"status": "differs"}, False), ({"status": "unproven"}, False),
                  ({"status": "none"}, False), ({"status": "waiting"}, False), ({"status": "new word"}, False)):
        st, _ = _looked(monkeypatch, v, _st(src))
        assert bool(st["verify"]) is not ok and st["land_check"]["result"] == (KL.FITS if ok else KL.HELD), v
    st, run = _looked(monkeypatch, {"status": "maker"}, _st(src, verify=["datasheet reader output: compare"]))
    assert run.asked == 0                            # held already: no look is bought


@lite
def test_the_setting_turns_it_off(monkeypatch):
    run, st = _Run(SEEN), _st()
    run.rules = {"datasheet": {"pad_drawing_check": "off"}}
    run.kicad_land_drawn(st, {"name": "x", "parameters": []}, {}, {})
    assert run.asked == 0 and not st["verify"]


@lite
def test_without_a_key_or_a_part_number_there_is_nothing_to_compare(monkeypatch):
    run = _Run([])
    run.sources, run.reader, run.rules = ("kicad", "datasheet"), type("R", (), {"assistant": None, "key": None})(), None
    item = {"name": "x", "parameters": [{"name": "Manufacturer Part Number", "value": "CP2102N-A02-GQFN28"}]}
    ask = lambda mpn, it: L.Run.maker_drawings(run, _st(), it, {"value": mpn}, {}, mpn, "QFN-28")
    assert ask("CP2102N-A02-GQFN28", item)["status"] == "none" and "key" in ask("CP2102N-A02-GQFN28", item)["why"][0]
    assert "part number" in ask("", item)["why"][0]
    # a look saved while there was a key still counts without one
    looks = {"status": "read", "lands": [], "outlines": []}
    d = pathlib.Path(tempfile.mkdtemp())
    run.reader.drawings, run.reader.results = lambda job, package: looks, type("C", (), {"dir": d})()
    run.datasheet_pdf = lambda *a: (b"%PDF", None)
    assert ask("CP2102N-A02-GQFN28", item)["status"] == "none"                       # (no saved look: no PDF is fetched)
    (d / "pads-1.json").write_text(json.dumps({"part": "CP2102N-A02-GQFN28", "look": DR.version(), "message": {}}), encoding="utf-8")
    assert ask("CP2102N-A02-GQFN28", item) is looks
    assert L.Run.maker_drawings(run, _st(), item, {}, {}, "X", "QFN-28", {"part": "X", "data": b"%PDF"}) is looks
    run.sources = ("kicad",)
    assert "off" in ask("CP2102N-A02-GQFN28", item)["why"][0]


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_kicad_land_check_1222"]))
