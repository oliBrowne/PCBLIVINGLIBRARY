"""EasyEDA is asked last, whatever the source order (Oliver 2026-12-07). The live 110-part benchmark on 2026-12-07 ran
with --sources easyeda,standard,datasheet: EasyEDA answered first, and as every EasyEDA conversion is held for a person's
look, 10 parts (6 even after the EasyEDA land checks) stayed held while the standard table or the datasheet read could
have built them; the datasheet-read parts of that run were 34/34 right. EasyEDA's facts (its datasheet link, maker,
LCSC number, package) are still taken at its place in the order, so the later sources see them.
Run:  python -m tests.test_easyeda_last"""
import tempfile
from unittest import mock

from ecadlib import librarian as L, rules as RU
from tests import test_librarian as TL

HEAD = TL.BOM.split("\n")[0]
IC = "U1,1,TPS1234DSGR,SOIC-8_3.9x4.9mm_P1.27mm,ACME,TPS1234DSGR,C3003,Test regulator,"


def _http():
    return TL.FakeHTTP({"C3003": TL.ee_as("TPS1234DSGR", "C3003", TL.SOIC8)})


def _run(line, sources, http=None, datasheet=None):
    """Runs one BOM line; datasheet(st): a stand-in for the datasheet read (called with the part's state)."""
    calls = []
    real = {s: getattr(L.Run, f"src_{s}") for s in ("easyeda", "standard")}

    def spy(name):
        def f(self, st, *a, **kw):
            calls.append((name, bool(st["symbol"]), bool(st["footprint"])))
            if name == "datasheet":
                return datasheet(self, st, *a) if datasheet else None
            return real[name](self, st, *a, **kw)
        return f
    with tempfile.TemporaryDirectory() as d, \
            mock.patch.object(L.Run, "src_easyeda", spy("easyeda")), \
            mock.patch.object(L.Run, "src_standard", spy("standard")), \
            mock.patch.object(L.Run, "src_datasheet", spy("datasheet")):
        items, http = TL.run(d, http or _http(), bom=HEAD + "\n" + line + "\n", sources=sources)
        return next(iter(items.values())), calls


def test_default_order_asks_easyeda_last():
    assert RU.DEFAULT_SOURCES[-1] == "easyeda" and list(RU.DEFAULTS["sources"]["order"])[-1] == "easyeda"
    assert L.build_order(["easyeda", "standard", "datasheet"]) == ["standard", "datasheet", "easyeda"]
    assert L.build_order(["kicad", "easyeda", "standard"]) == ["kicad", "standard", "easyeda"]
    assert L.build_order(["standard", "datasheet"]) == ["standard", "datasheet"]
    assert L.build_order(["easyeda"]) == ["easyeda"]


def test_the_datasheet_read_gets_its_turn_before_easyeda():
    # the benchmark's ISL8117FVEZ / ATSAME70: the standard table built the land, EasyEDA's symbol then held the part
    seen = {}

    def read(self, st, *a):
        seen.update(symbol=st["symbol"], footprint=(st["footprint"] or {}).get("source"),
                    link=st["found"].get("datasheet"))
    it, calls = _run(IC, ["easyeda", "standard", "datasheet"], datasheet=read)
    assert [c[0] for c in calls] == ["standard", "datasheet", "easyeda"], calls
    assert seen["symbol"] is None and seen["footprint"].startswith("standard:"), seen
    # EasyEDA's facts were taken at its place in the order: the read sees its datasheet link
    assert seen["link"] and "C3003" in seen["link"][1], seen


def test_easyeda_still_builds_what_no_other_source_could():
    it, calls = _run(IC, ["easyeda", "standard", "datasheet"])         # the read built nothing (no key)
    assert [c[0] for c in calls] == ["standard", "datasheet", "easyeda"], calls
    assert it["source"]["symbol"] == "easyeda:C3003", it["source"]       # EasyEDA's symbol on the standard land
    assert it["status"] == "held"


def test_easyeda_is_not_asked_to_build_a_part_the_others_built():
    # a chip resistor the standard table builds whole: EasyEDA (first in the given order) is never asked to build it
    it, calls = _run("R1,1,10k,R_0603_1608Metric,ACME,RC0603-10K,C1001,Resistor 10k 0603,",
                     ["easyeda", "standard", "datasheet"], http=TL.FakeHTTP({"C1001": TL.ee_as("RC0603-10K", "C1001")}))
    assert [c[0] for c in calls] == ["standard"], calls
    assert it["source"]["footprint"].startswith("standard:") and not it["source"]["symbol"].startswith("easyeda"), it
    assert any("easyeda C1001: not needed" in t for t in it["librarian"]["tried"]), it["librarian"]["tried"]


def test_a_wrong_lcsc_number_is_still_said_once_when_others_build_the_part():
    # the BOM's LCSC number is another part: said (fix the BOM) even though EasyEDA is never asked to build
    it, calls = _run("U1,1,OTHERPART1,SOIC-8_3.9x4.9mm_P1.27mm,ACME,OTHERPART1,C3003,Test regulator,",
                     ["easyeda", "standard"])
    said = [r for r in it["librarian"]["review"] if "LCSC C3003 is TPS1234DSGR" in r]
    assert len(said) == 1, it["librarian"]["review"]


def test_easyedas_symbol_is_not_put_beside_a_standard_land_of_another_size():
    # BUK7M10-40EX (live benchmark 2026-12-07): the standard table builds LFPAK33 first now; EasyEDA's SOT-1210 land
    # is placed alike pad by pad but spread 3.00 mm against LFPAK33's 2.25: its symbol, numbered for it, is not used
    from tests import test_easyeda_check as TE
    by = {"BUK7M10-40EX": "Q1,1,BUK7M10-40EX,LFPAK33,Nexperia,BUK7M10-40EX,C458171,MOSFET N-CH 40V LFPAK33,"}
    it, calls = _run(by["BUK7M10-40EX"], ["easyeda", "standard"], http=TL.FakeHTTP({"C458171": TE._live("C458171")}))
    assert it["source"]["footprint"].endswith(":LFPAK33") and it["source"]["symbol"] is None, it["source"]
    assert any("symbol not used" in t and "another size of package" in t for t in it["librarian"]["tried"]), \
        it["librarian"]["tried"]


def test_a_package_only_easyeda_names_releases_nothing():
    # review 2026-12-07: with EasyEDA last, the standard table built the land from EasyEDA's own package name (the
    # triage's only case text, no BOM package) and the part came out ready, where EasyEDA's build had been held.
    # EasyEDA's CAD label is not a part search's listing: the standard table does not build from it, nor does it
    # confirm a package; the datasheet read (or EasyEDA, held) gets the part
    for line, land in (("D1,1,SS14,,ACME,SS14,C2002,Schottky diode 40V 1A,", "D_SOD-123"),
                       ("D2,1,RED,,ACME,XL-1608SURC,C2002,LED red,", "LED_0603_1608Metric"),
                       ("Q1,1,MMBT3904X,,ACME,MMBT3904X,C2002,NPN transistor,", "SOT-23")):
        mpn = line.split(",")[5]
        pay = TL.ee_land(mpn, "C2002", land)
        pay["result"]["description"] = "diode"
        it, calls = _run(line, ["kicad", "easyeda", "standard", "datasheet"], http=TL.FakeHTTP({"C2002": pay}))
        assert it["status"] == "held", (mpn, it["source"], it["hold_reasons"])
        assert not str(it["source"]["footprint"] or "").startswith("standard:") or it["source"]["symbol"] \
            and str(it["source"]["symbol"]).startswith("easyeda:"), (mpn, it["source"])


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok", n)
