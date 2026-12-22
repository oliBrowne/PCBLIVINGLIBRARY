"""2026-12-22: one record per part from every part search's answer (ecadlib.part_record).

The first source's facts filled the triage row and every later source's were dropped unread, so two distributors that
disagree on a part's package looked like one that is sure. Now every answer is kept under its source's name, a
difference is said, and a part whose built land any one listing contradicts is held. Agreement releases nothing.
Run:
    python -m tests.test_part_record_1222"""
import csv, json
from pathlib import Path

from tests.fixtures_lite import lite
from tests.sourcing_fixtures import Router, npart, spec

from ecadlib import bom_triage as BT, librarian as LB, part_lookup as S, part_record as PR, providers as P
from ecadlib.kicad_index import KiCadIndex


class Says(P.Provider):
    """A part search that gives one fixed answer."""
    def __init__(self, name, mpn="SS34", maker="onsemi", package="", error="", **extra):
        super().__init__(Router(lambda m, u, b: (404, "")))
        self.name, self.r = name, P.SourceResult(name, found=not error, mpn=mpn, manufacturer=maker, package=package,
                                                 error=error, extra=extra)

    def lookup(self, line):
        return self.r


def _row(*provs, maker="onsemi", mpn="SS34"):
    line = {"designator": "D1", "qty": "1", "mpn": mpn, "manufacturer": maker, "value": mpn}
    return BT.triage([line], KiCadIndex([]), list(provs), provs[0].http)[0]


def _clash(row, built):
    return LB.package_clash({"footprint": {"source": f"standard:{built}"}}, {}, {}, row, "D")


def test_every_source_keeps_its_own_facts():
    r = _row(Says("digikey", package="DO-214AB, SMC", device_package="SMC", height='0.103" (2.62mm)', lifecycle="active"),
             Says("mouser", package="SMC", lifecycle="nrnd", datasheet="https://www.mouser.com/a.pdf"))
    f = r.record.sources
    assert list(f) == ["digikey", "mouser"], f
    assert f["digikey"]["device_package"] == "SMC" and f["digikey"]["lifecycle"] == "active", f
    assert f["mouser"]["lifecycle"] == "nrnd" and f["mouser"]["datasheets"] == ["https://www.mouser.com/a.pdf"], f
    assert (r["src_package"], r["src_package_from"]) == ("DO-214AB, SMC", "digikey"), r       # the row as before
    assert r["src_conflicts"] == "" and "disagree" not in r["notes"], r


def test_a_second_listing_that_names_another_package_holds_the_part():
    r = _row(Says("digikey", package="DO-214AC, SMA"), Says("mouser", package="DO-214AB, SMC"))
    assert r["src_package"] == "DO-214AC, SMA", r
    assert "digikey says 'DO-214AC, SMA'" in r["src_conflicts"] and "mouser says 'DO-214AB, SMC'" in r["src_conflicts"], r
    assert "part searches disagree: package" in r["notes"], r
    assert "mouser" in (_clash(r, "D_SMA") or ""), _clash(r, "D_SMA")     # the first listing alone let it through
    assert _clash(r, "D_SMC"), "the first listing still holds its own contradiction"


def test_a_second_listing_with_another_lead_count_holds_the_part():
    r = _row(Says("digikey", package="TO-236-3, SC-59, SOT-23-3"), Says("mouser", package='24-TSSOP (0.173", 4.40mm Width)'))
    assert "24-pin" in (_clash(r, "SOT-23") or ""), _clash(r, "SOT-23")
    r = _row(Says("digikey", package="SOT-23-5 Thin, TSOT-23-5"), Says("mouser", package="SOT-23-THIN"))
    assert _clash(r, "SOT-23-5") is None and r["src_conflicts"] == "", r          # it gives no lead count: no difference


def test_one_land_under_two_names_is_no_difference():
    r = _row(Says("digikey", package="DO-214AB, SMC"), Says("lcsc", package="SMC(DO-214AB)"))
    assert r["src_conflicts"] == "" and _clash(r, "D_SMC") is None, r


def test_agreement_confirms_nothing_more_than_one_listing_does():
    one = _row(Says("digikey", package="Nonstandard"))
    two = _row(Says("digikey", package="Nonstandard"), Says("mouser", package="Nonstandard"), Says("nexar", package="Nonstandard"))
    for r in (one, two):
        assert not LB._search_confirms(r, "D_SMC", True, "D") and r["src_package"] == "", r


def test_another_makers_or_a_near_number_gives_no_facts():
    r = _row(Says("digikey", maker="Vishay", package="DO-214AC, SMA"), Says("mouser", mpn="SS34FA", package="SOD-123FA",
                                                                         datasheet="https://www.mouser.com/n.pdf"))
    assert r.record.sources == {} and r["src_package"] == "" and r["src_conflicts"] == "", r
    assert r["src_datasheet"] == "https://www.mouser.com/n.pdf", r                  # (a near number's link: as before)
    assert PR.other_packages(r) == [], r


def test_easyeda_label_and_a_case_that_names_no_land_are_no_listing():
    r = _listings("DO-214AC, SMA", easyeda="SMC", mouser="0603, 3 PC Pad", nexar="SMB")
    assert PR.other_packages(r) == [("nexar", "SMB")], PR.other_packages(r)
    assert PR.other_packages(dict(r)) == PR.other_packages(None) == []      # read back from a file: the first listing only


@lite
def test_the_record_is_written_to_no_file_and_no_answer(tmp_path, monkeypatch):
    """Nexar's data may be stored for 24 hours, Mouser's not at all: what the sources said stays in memory."""
    from ecadlib import app, mcp_server as MCP
    monkeypatch.setattr(app.Workspace, "_provider_classes", lambda self: [
        lambda http: Says("digikey", package="DO-214AC, SMA"),
        lambda http: Says("mouser", package="DO-214AC, SMA", device_package="ONLY-MOUSER-SAYS", lifecycle="nrnd", pins=77)])
    (tmp_path / "b.csv").write_text("Designator,MPN,Manufacturer,Qty\nD1,SS34,onsemi,1\n", encoding="utf-8")
    ws = app.Workspace(tmp_path)
    answers = [ws.triage("b.csv"), MCP.call_tool(ws, "triage_bom", {"bom": "b.csv"})]
    texts = [json.dumps(a, default=str) for a in answers]
    texts += [f.read_text(encoding="utf-8-sig") for f in Path(tmp_path, "reports").glob("triage_*")]
    assert len(texts) == 5, texts
    for t in texts:
        assert "ONLY-MOUSER-SAYS" not in t and "src_facts" not in t and "nrnd" not in t, t
    row = answers[0]["rows"][0]
    assert row.record.sources["mouser"]["pins"] == 77, row.record.sources                     # the run itself has it
    with open(next(Path(tmp_path, "reports").glob("triage_*.csv")), encoding="utf-8-sig", newline="") as f:
        saved = next(csv.DictReader(f))
    assert _clash(saved, "D_SMA") is None and _clash(saved, "D_SMC"), "a saved row: the first listing only, as before"


def test_a_plugins_odd_values_stop_nothing():
    r = _row(Says("digikey", package="8-SOIC"),
             Says("plug", package="SMC\ud800", pins="8", lifecycle=__import__("datetime").date(2026, 1, 1),
                  dims={"size": {1, 2}}, datasheets="https://x.com/a.pdf"))
    assert r.record.sources["plug"]["pins"] == 8 and r["src_datasheet"] == "https://x.com/a.pdf", r
    json.dumps(r, ensure_ascii=False).encode("utf-8")                    # as triage.csv and the .json are written
    for odd in ("x", -1, 3.5, [8], {"a": 1}, True, object()):
        r = _row(Says("digikey", package="8-SOIC"), Says("plug", package="8-SOIC", pins=odd, height=odd, dims=odd,
                                                         device_package=odd, lifecycle=odd))
        assert r.record.sources["plug"]["pins"] == 8 and not r["src_conflicts"].startswith("pins"), (odd, r)


def _listings(first, **others):
    """A row as triage makes it from the first listing's package text and the others'."""
    r = PR.Row(src_package=first, src_package_from="digikey")
    r.record = PR.PartRecord()
    r.record.sources = {s: {"package": t} for s, t in {"digikey": first, **others}.items()}
    return r


DFN, QFN = "DFN-8-1EP_3x3mm_P0.65mm_EP1.7x2.05mm", "VQFN-24-1EP_4x4mm_P0.5mm_EP2.45x2.45mm"
SO_EP = "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm"


def test_other_words_for_the_land_built_are_no_conflict():
    for built, first, said in ((DFN, "8-DFN", "QFN-8"), (DFN, "8-DFN", "LFCSP-8"), (DFN, "8-DFN", "DFN-9"),
                               ("DFN-8_2x2mm_P0.5mm", "8-DFN", "QFN-8"), (QFN, "24-VQFN", "25-QFN"),
                               ("Analog_LFCSP-16-1EP_4x4mm_P0.65mm_EP2.1x2.1mm", "16-LFCSP", "17-QFN (4x4)"),
                               (SO_EP, "8-SOIC", "9-SOIC"), ("SOT-23-5", "SOT-23-5", "SOT-23-THIN-5")):
        r = _listings(first, mouser=said)
        assert _clash(r, built) is None and r.record.conflicts() == [], (built, said, _clash(r, built), r.record.conflicts())


def test_another_package_in_a_later_listing_still_holds():
    for built, first, said in ((DFN, "8-DFN", "DFN-10"), (DFN, "8-DFN", "10-QFN"), (DFN, "8-DFN", "8-SOIC"),
                               ("DFN-8_2x2mm_P0.5mm", "8-DFN", "DFN-9"), (DFN, "8-DFN", "8-QFN (5x5)"), (QFN, "24-VQFN", "26-QFN"),
                               (QFN, "24-VQFN", "VQFN-25-1EP"), (QFN, "24-VQFN", "25-QFN (5x5)"),
                               (SO_EP, "8-SOIC", "10-SOIC"), (SO_EP, "8-SOIC", "9-TSSOP"),
                               ("SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC", "9-SOIC"), ("SOT-23-5", "SOT-23-5", "SOT-23-THIN-6")):
        said_by = _clash(_listings(first, mouser=said), built)
        assert said_by and "mouser" in said_by and repr(said) in said_by, (built, said, said_by)
    for built, first in ((DFN, "QFN-8"), (QFN, "25-QFN"), (SO_EP, "9-SOIC")):
        assert _clash(_listings(first), built), ("the first listing is read as strictly as before", built, first)


def test_datasheet_links_of_all_sources_in_order_each_once():
    a, b, c = "https://www.ti.com/x.pdf", "https://mm.digikey.com/x.pdf", "https://www.mouser.com/x.pdf"
    r = _row(Says("digikey", datasheet=a, datasheets=[a, b]), Says("mouser", datasheet=c, datasheets=[c, a]))
    assert (r["src_datasheet"], r["src_datasheet_from"], r["src_datasheet_more"]) == (a, "digikey", f"{b} {c}"), r


def test_pins_and_heights_that_differ_are_said():
    r = _row(Says("digikey", package="8-SOIC", height='0.069" (1.75mm)'),
             Says("nexar", pins=14, height='0.047" (1.20mm)'))
    assert "pins: digikey says '8', nexar says '14'" in r["src_conflicts"] and "height: " in r["src_conflicts"], r
    r = _row(Says("digikey", package="20-VFQFN", height='0.039" (1.00mm)'), Says("nexar", pins=21, height='0.035" (0.90mm)'))
    assert r["src_conflicts"] == "", r                                # the exposed pad counted; a max beside a typical
    assert [PR.pin_count(t) for t in ("8-SOIC", "14-VFLGA Module", "TO-263-6, D2PAK (5 Leads + Tab)", "0603", "0-X")] \
        == [8, 14, None, None, None]


def test_a_source_that_failed_adds_nothing():
    r = _row(Says("digikey", package="DO-214AC, SMA"), Says("mouser", package="SMC", error="HTTP 500"))
    assert list(r.record.sources) == ["digikey"] and r["src_conflicts"] == "", r


@lite
def test_pin_count_and_stated_lifecycle_reach_the_record(monkeypatch):
    monkeypatch.setenv("NEXAR_SUPPLY_TOKEN", "tok")
    part = npart("SS34", "onsemi", [spec("Number of Pins", "2", "numberofpins"), spec("Case/Package", "SMC", "case_package")],
                 lifecycle="NRND")
    nexar = P.Nexar(Router(lambda m, u, b: (200, {"data": {"supSearchMpn": {"hits": 1, "results": [{"part": part}]}}})))
    f = _row(nexar).record.sources["nexar"]
    assert f["pins"] == 2 and f["lifecycle"] == "nrnd" and f["package"] == "SMC", f
    said = S.mouser_info({"ManufacturerPartNumber": "SS34", "Manufacturer": "onsemi"}, "mouser")
    assert "lifecycle" not in P.from_part_info(said, P.SourceResult("mouser")).extra     # an empty field is no "active"


def test_dnp_and_looked_up_rows_have_the_same_columns():
    lines = [{"designator": "D1", "mpn": "SS34", "dnp": True}, {"designator": "D2", "mpn": "SS34"}]
    a, b = BT.triage(lines, KiCadIndex([]), [Says("digikey")], Router(lambda m, u, b: (404, "")))
    assert set(a) == set(b), set(a) ^ set(b)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
