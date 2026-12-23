"""End to end through librarian.run (sources: datasheet, offline), with the datasheet read, the second read and the PDF
pin-text check faked: what the tab-stub and DIP rules release and what they hold (reviews 2026-12-08). A middle lead
the BOM's TO-263-2 counts out is released only on the datasheet's own two-lead name with nothing drawn there, else
built and held for a person; a plain DIP whose read gives a body the second read confirms is released on KiCad's DIP
land."""
import copy
from ecadlib import crosscheck as CC, librarian as L, messages as M, pin_text as PT
from tests.fixtures_lite import lite, no_scan

LEADS3 = [{"number": "1", "side": "L", "offset": -2.54}, {"number": "2", "side": "L", "offset": 0.0},
          {"number": "3", "side": "L", "offset": 2.54}]
D2PAK = {"name": "D2Pak (TO-263AB)", "package_type": "gullwing", "pin_count": 4, "tab": {"number": "4", "side": "R"},
         "pin_positions": LEADS3, "body_length": {"min": 9.65, "nom": 10.16, "max": 10.67},
         "body_width": {"min": 8.38, "nom": 9.0, "max": 9.65}, "pitch": 2.54,
         "lead_span": {"min": 14.61, "nom": 15.24, "max": 15.88},
         "terminal_length": {"min": 1.78, "nom": 2.3, "max": 2.79}, "terminal_width": {"min": 0.51, "nom": 0.75, "max": 0.99}}
IR = [("1", "G"), ("2", "D"), ("3", "S"), ("4", "D")]


class _Reader:
    estimate_only, model, offline, key, assistant, effort = False, "m", False, "k", None, "x"

    def __init__(self, text, out):
        self.text, self.out, self.cfg = text, out, {}

    def _page_texts(self, data, digest):
        return [self.text]


def _run(tmp_path, monkeypatch, spec, pins, text, bom_fp, mpn, row=None):
    runs = sorted(tmp_path.glob("run*"))                  # each run its own folder: a second run in the same output
    tmp_path = tmp_path / f"run{len(runs)}"               # folder would take the first one's answers
    tmp_path.mkdir()

    def fake_second(reader, job, first, first_pins, model):
        rec = {"source": "second read", "against": "second read (m)", "model": "m"}
        rec.update(CC.against_read(first, CC.critical(spec), first_pins, first_pins), pages=None, via="api")
        return rec

    def src(self, st, item, ln, r, kind, m, fp_name, sym_name):
        self.reader = _Reader(text, tmp_path / "out")
        res = {"spec": copy.deepcopy(spec), "symbol": {"pins": [{"num": n, "name": s, "type": "passive"} for n, s in pins]},
               "sidecar": {"pdf": {"url": "https://x.example/ds.pdf", "where": "BOM"}}, "needs_review": []}
        job = {"url": "https://x.example/ds.pdf", "where": "BOM", "part": m or item["name"], "name": item["name"],
               "data": b"%PDF-1.4", "package": fp_name, "src_hash": "h", "fp_needed": not st["footprint"],
               "search_package": L.case_land(L.search_case(r)) or "", "search_description": str(r.get("src_description") or "")}
        res["cross_check"] = CC.run(self.reader, job, res, "m")
        self.put_datasheet(st, res, job, fp_name, sym_name)

    triage = L.T.triage

    def rows(*a, **k):
        got = triage(*a, **k)
        for r in got:
            r.update(row or {})
        return got
    monkeypatch.setattr(L.T, "triage", rows)
    monkeypatch.setattr(L.Run, "src_datasheet", src)
    monkeypatch.setattr(CC, "second_read", fake_second)
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "agreed", "pins": len(pins), "page": 3, "where": "pins"})
    (tmp_path / "bom.csv").write_text("Designator,Qty,Value,Footprint,MPN,Manufacturer,Description\n"
                                      f"U1,1,{mpn},{bom_fp},{mpn},Acme,part\n", encoding="utf-8")
    it = L.run(tmp_path / "bom.csv", out=tmp_path / "out", sources=["datasheet"], offline=True, cache=tmp_path / "cache",
               rules={}, log=lambda *a, **k: None)[0]
    _run.item = it
    return it.get("status"), (it.get("source") or {}).get("footprint"), [str(h) for h in it.get("hold_reasons") or ()]


DK2 = {"src_description": "MOSFET N-CH 150V 99A D2PAK", "src_manufacturer": "Acme"}


@lite
def test_a_drawn_stub_dropped_on_the_jedec_name_is_built_but_held(tmp_path, monkeypatch):
    status, fp, holds = _run(tmp_path, monkeypatch, D2PAK, IR, "", "TO-263-2", "XFET4115S", DK2)
    assert fp and fp.endswith(":TO-263-2") and status == "held", (status, fp, holds)
    assert any("middle lead cut short" in h for h in holds), holds
    assert "datasheet.tab_stub_drawn" in {M.explain(h)["code"] for h in holds}, holds


@lite
@no_scan
def test_a_stub_the_drawing_leaves_out_is_released_on_the_two_lead_name(tmp_path, monkeypatch):
    spec = dict(D2PAK, pin_positions=[p for p in LEADS3 if p["number"] != "2"])
    status, fp, holds = _run(tmp_path, monkeypatch, spec, IR, "", "TO-263-2", "XFET4115S", DK2)
    assert fp and fp.endswith(":TO-263-2") and not any("middle lead" in h for h in holds), (status, fp, holds)
    assert status == "ready", holds
    # the same drawing under a bare "D2PAK" (no TO-263AB, no "2 Leads + Tab"): built on the BOM's count, held
    status, fp, holds = _run(tmp_path, monkeypatch, dict(spec, name="D2PAK"), IR, "", "TO-263-2", "XFET4115S", DK2)
    assert fp and fp.endswith(":TO-263-2") and status == "held", (status, fp, holds)
    assert "datasheet.tab_stub_unnamed" in {M.explain(h)["code"] for h in holds}, holds


@lite
def test_a_full_middle_lead_is_never_dropped(tmp_path, monkeypatch):
    reg = [("1", "IN"), ("2", "GND"), ("3", "OUT"), ("4", "GND")]
    for name, leads in (("D2PAK", LEADS3), ("D2PAK, JEDEC TO-263AA", [p for p in LEADS3 if p["number"] != "2"])):
        status, fp, holds = _run(tmp_path, monkeypatch, dict(D2PAK, name=name, pin_positions=leads), reg, "",
                                 "TO-263-2", "XREG1085S", {"src_description": "IC REG LDO 3.3V 1A D2PAK",
                                                                     "src_manufacturer": "Acme"})
        assert status == "held" and not (fp or "").endswith(":TO-263-2"), (name, status, fp, holds)


@lite
@no_scan
def test_a_plain_dip_with_a_confirmed_body_is_released_on_kicads_land(tmp_path, monkeypatch):
    pins = [(str(i), n) for i, n in enumerate(["OUT1", "IN1-", "IN1+", "GND", "IN2+", "IN2-", "OUT2", "VCC"], 1)]
    read = {"name": "PDIP-8", "package_type": "custom", "pin_count": 8, "pad_table": None, "land": None,
            "body_length": {"nom": 9.81}, "body_width": {"nom": 6.35}, "unresolved": ["pitch", "lead_span"]}
    text = "PART NUMBER PACKAGE BODY SIZE (NOM)\nLM358 PDIP (8) 9.81 mm x 6.35 mm\nSOIC (8) 4.90 mm x 3.91 mm\n"
    row = {"src_package": "8-DIP (0.300\", 7.62mm)", "src_description": "IC OPAMP GP 2 CIRCUIT 8DIP"}
    status, fp, holds = _run(tmp_path, monkeypatch, read, pins, text, "DIP-8", "LM358P", row)
    assert (status, fp) == ("ready", "standard:Package_DIP:DIP-8_W7.62mm"), holds
    assert "datasheet.dip_rescue" in {M.explain(r)["code"] for r in _run.item["librarian"]["review"]}
    # the same part sold as VSSOP under a BOM that says DIP-8: no DIP land stands in
    row = {"src_package": "8-TSSOP, 8-MSOP (0.118\", 3.00mm Width)", "src_description": "IC OPAMP GP 2 CIRCUIT 8VSSOP"}
    status, fp, holds = _run(tmp_path, monkeypatch, read, pins, text, "DIP-8", "LM358DGKR", row)
    assert status == "held" and fp != "standard:Package_DIP:DIP-8_W7.62mm", (status, fp, holds)
