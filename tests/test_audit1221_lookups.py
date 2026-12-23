"""Lookups: what the part search says of a part, what is kept of an answer, what is said of a rejected key, and the
search of a part's BOM line (tester's findings of 2026-12-22).
Run:  python3 -m tests.run_all test_audit1221_lookups"""
import contextlib, csv, io

from ecadlib import librarian as L, providers as P, stdparts as SP
from tests.fixtures_lite import lite

HEAD = ("Designator", "Quantity", "Value", "Footprint", "Manufacturer", "Manufacturer Part Number", "Description")


def _run(tmp_path, monkeypatch, lines, name="lib", fails=False):
    """BOM lines (designator, value, footprint, maker, MPN, BOM description, the part search's description, its package)
    through a run with the offline standard parts -> {MPN: plan item}. fails: the part search answers nothing."""
    listed = {x[4]: x for x in lines}

    def lookup(self, ln):
        res = P.SourceResult("digikey", mpn=ln.get("mpn"))
        if fails:
            res.error = "HTTP 500"
            return res
        _, _, _, maker, _, _, text, package = listed[ln["mpn"]]
        res.found, res.manufacturer, res.package = True, maker, package
        res.extra["description"] = text
        return res
    monkeypatch.setattr(P.DigiKey, "lookup", lookup)
    monkeypatch.setattr(P.DigiKey, "configured", lambda self: True)
    bom = tmp_path / "bom.csv"
    with open(bom, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([HEAD, *[(d, 1, v, fp, mk, mpn, desc) for d, v, fp, mk, mpn, desc, _, _ in lines]])
    items = L.run(bom, out=tmp_path / name, sources=["standard"], providers=["digikey"], cache=tmp_path / "cache", rate=0,
                  log=lambda *a, **k: None)
    return {L._par(i)["Manufacturer Part Number"]: i for i in items}


def _drawn(item):
    return item["status"], str(item["source"]["symbol"]).split(":")[-1]


C06, C08, C12 = "0603 (1608 Metric)", "0805 (2012 Metric)", "1206 (3216 Metric)"


@lite
def test_the_symbol_is_the_kind_only_the_part_search_names(tmp_path, monkeypatch):
    """The BOM gives a value, a footprint and a part number, and only the distributor's text says what the part is."""
    want = {
        ("L1", "600R", "0603", "Laird", "XB1", "", "FERRITE BEAD 600 OHM 0603 1LN", C06): "FerriteBead",
        ("L2", "4.7uH", "0603", "Murata", "XL2", "", "FIXED IND 4.7UH 1A 110 MOHM SMD", C06): "L",
        ("L7", "600R", "0603", "Murata", "XB7", "", "EMI Filter Beads, Chips & Arrays 600 OHM 25%", C06): "FerriteBead",
        ("FB3", "4.7uH", "0603", "Murata", "XL3", "", "FIXED IND 4.7UH 1A 110 MOHM SMD", C06): "L",   # a coil as FB3
        ("FB4", "600R", "0603", "Murata", "XB4", "", "FERRITE BEAD 600 OHM 0603 1LN", C06): "FerriteBead",
        ("D1", "", "SOD-123", "onsemi", "XD1", "", "DIODE SCHOTTKY 40V 1A SOD123", "SOD-123"): "D_Schottky",
        ("D2", "", "SOD-123", "onsemi", "XD2", "", "DIODE SCHOTTK 40V 1A SOD123", "SOD-123"): "D_Schottky",
        ("D3", "5V1", "SOD-123", "onsemi", "XD3", "", "DIODE ZENER 5.1V 500MW SOD123", "SOD-123"): "D_Zener",
        ("D4", "", "SOD-123", "onsemi", "XD4", "", "DIODE STANDARD 100V 150MA SOD123", "SOD-123"): "D",
        ("D5", "GREEN", "0603", "Lite-On", "XD5", "", "LED GREEN CLEAR 0603 SMD", C06): "LED",
        ("D6", "", "0603", "Kingbright", "XD6", "", "LED YLW-GRN 0603 SMD", C06): "LED",                 # one colour
        ("D7", "", "0603", "Kingbright", "XD7", "", "Emerald Green 0603 Light Emitting Diodes (LED) ROHS", C06): "LED",
        ("F1", "500mA", "Fuse:Fuse_1206_3216Metric", "Littelfuse", "XF1", "", "PTC RESET FUSE 6V 500MA 1206", C12): "Polyfuse",
        ("F2", "500mA", "Fuse:Fuse_1206_3216Metric", "Littelfuse", "XF2", "", "FUSE BRD MNT 500MA 63VAC 63VDC", C12): "Fuse",
        ("R1", "10k", "0603", "Yageo", "XR1", "", "RES 10K OHM 1% 1/10W 0603", C06): "R_US",
        ("C1", "100nF", "0603", "Kemet", "XC1", "", "CAP CER 0.1UF 50V X7R 0603", C06): "C"}
    got = _run(tmp_path, monkeypatch, list(want))
    assert {k[4]: _drawn(got[k[4]]) for k in want} == {k[4]: ("ready", sym) for k, sym in want.items()}
    assert got["XB1"]["symbol"]["ref"] == L.FERRITE_SYMBOL and got["XL3"]["symbol"]["ref"] == "Inductor"


@lite
def test_a_part_the_part_search_calls_another_kind_is_not_released(tmp_path, monkeypatch):
    """Each was released: an array as one resistor, a common-mode choke as a two-pin coil, a trimmer as a resistor ..."""
    lines = [
        ("R1", "10k", "1206", "Yageo", "XA1", "", "RES ARRAY 4 RES 10K OHM 1206", C12),
        ("R2", "100k", "1206", "Bourns", "XA2", "", "TRIMMER 100K OHM 0.1W SMD", C12),
        ("R3", "1k", "0603", "Laird", "XA3", "", "FERRITE BEAD 1 KOHM 0603 1LN", C06),
        ("L4", "90R", "0805", "Murata", "XA4", "", "CMC 330MA 2LN 90 OHM SMD", C08),
        ("L5", "25V", "0805", "Littelfuse", "XA5", "", "VARISTOR 25V 120A 0805", C08),
        ("L6", "10k", "0603", "Yageo", "XA6", "", "RES 10K OHM 1% 1/10W 0603", C06),
        ("L13", "", "0603", "Murata", "XA13", "Inductor 10nH", "FILTER LC 470PF SMD", C06),
        ("C7", "100nF", "0603", "Murata", "XA7", "X7R 50V", "CAP FEEDTHRU 0.1UF 20% 50V 0603", C06),
        ("D8", "", "SOD-523", "Skyworks", "XA8", "", "DIODE VARACTOR 15V SINGLE SC79", "SC-79, SOD-523"),
        ("D9", "5V", "SOD-323", "Nexperia", "XA9", "", "TVS DIODE 5VWM 14VC SOD323", "SOD-323"),   # one way or both?
        ("D10", "", "SOD-123", "onsemi", "XA10", "Zener diode", "DIODE SCHOTTKY 40V 1A SOD123", "SOD-123"),
        ("D11", "", "LED_SMD:LED_0603_1608Metric", "Lite-On", "XA11", "", "LED GREEN CLEAR 0603 R/A SMD", C06),
        ("F12", "", "Fuse:Fuse_1812_4532Metric", "Littelfuse", "XA12", "", "GDT 90V 5000A 2 POLE SMD", "1812 (4532 Metric)"),
        ("D14", "", "0603", "Kingbright", "XA14", "", "LED GRN/RED CLEAR 0603 SMD", C06),                 # two LEDs
        ("D15", "", "LED_SMD:LED_1206_3216Metric", "Kingbright", "XA15", "", "LED RED CLEAR 4SMD", C12),    # four pads
        ("D16", "", "LED_SMD:LED_1206_3216Metric", "Vishay", "XA16", "", "SENSOR PHOTODIODE 940NM 1206", C12),
        ("L17", "", "1206", "Johanson", "XA17", "", "RF ANT 2.4GHZ CHIP SOLDER SMD", C12),
        ("D18", "", "0603", "Kingbright", "XA18", "", "Green, Red 572nm Green, 631nm Red LED Indication - Discrete", C06),
        ("D19", "", "0603", "Lite-On", "XA19", "", "Emerald,Red 0603 Light Emitting Diodes (LED) ROHS", C06),      # LCSC
        ("D20", "", "0603", "Wurth", "XA20", "", "LED Red Green 2V @ 20mA", C06),
        ("D21", "", "0603", "Lite-On", "XA21", "", "LED RED CLEAR 0603 REV MNT", C06)]
    got = _run(tmp_path, monkeypatch, lines)
    assert {m for m, i in got.items() if i["status"] == "ready"} == set()
    assert "names a varistor: check which part" in " ".join(got["XA5"]["hold_reasons"])


def test_a_side_looking_led_is_held_whichever_source_drew_the_land():
    """KiCad's library, asked before the standard parts, reads no description: it gave the plain 0603 land."""
    def held(land, words, key="src_description"):
        return L.side_looking_clash({"footprint": {"source": land}}, {}, {key: words}, {key: words})
    for land in ("kicad:LED_SMD:LED_0603_1608Metric", "standard:LED_SMD:LED_1206_3216Metric"):
        for words in ("LED GREEN CLEAR 0603 R/A SMD", "LED RED CLEAR 1206 REVERSE MOUNT", "LED RED CLEAR 0603 REV MNT"):
            assert held(land, words) and held(land, words, "description"), (land, words)
        assert not held(land, "LED GREEN CLEAR 0603 SMD")
    assert not held("kicad:LED_SMD:LED_1206_3216Metric_ReverseMount_Hole1.8x2.4mm", "LED RED CLEAR 1206 REVERSE MOUNT")
    st = {"footprint": {"source": "kicad:LED_SMD:LED_0603_1608Metric"}}
    item = {"name": "X", "folder": "/Parts/Diodes", "footprint": {"ref": "0603"}, "symbol": {"ref": "X"}, "parameters": []}
    assert any("land of its own" in str(c) for c in L._clashes(st, item, {}, {"src_description": "LED RED SIDE VIEW 0603"}, "LED"))


@lite
def test_the_part_search_says_ntc_or_ptc(tmp_path, monkeypatch):
    got = _run(tmp_path, monkeypatch, [("R1", "10k", "0603", "Murata", "XT1", "", "THERMISTOR NTC 10KOHM 3380K 0603", C06)])["XT1"]
    assert _drawn(got)[1] == "Thermistor_NTC" and not [h for h in got["hold_reasons"] if "NTC or PTC is not said" in h]


def test_the_words_distributors_cut_short():
    for text in ("DIODE SCHOTTK 40V 2A POWERDI 123", "DIODE SCHOTT 100V 150MA SOD123F", "DIODE-SHOTKEY_SOD-123"):
        assert SP.symbol_kind("D", "X", "D_SOD-123", text)[0] == SP.symbol_kind("D", "X", "D_SOD-123", "", text)[0] == "D_Schottky", text
        assert SP.single_diode_kind(text.replace("-", " ")) == "D_Schottky", text
    assert SP.single_diode_kind("DIODE ARR SCHOTT 30V 200MA SOT23") is None                 # two diodes
    assert SP.symbol_kind("D", "X", "D_SOD-123", "DIODE STANDARD 100V 150MA SOD123")[0] == "D"
    for text in ("PTC RESTTBLE 2.6A 16V CHIP 1812", "PTC RESET 6V LO RHO 1206 4.50A", "PTC RESET FUSE 16V 750MA 1812"):
        assert SP.sensor_kind((text,), "", "PTC1") is None, text                            # a fuse, not a thermistor
    assert SP.sensor_kind(("THERMISTOR PTC 470 OHM 20% 0603",), "", "PTC1") == "PTC"
    assert SP.multi_terminal("POT 10K OHM 6MM CERAMIC SIDE ADJ") and not SP.multi_terminal("Pot core inductor 10uH")
    assert not SP.multi_terminal("LED RED CLEAR T-1 3/4 T/H") and SP.multi_terminal("RES 0.01 OHM 4-T 2512")


@lite
def test_a_finished_bead_keeps_the_link_to_the_symbol_it_was_built_with(tmp_path, monkeypatch):
    """A bead an older version released as a coil is not rebuilt behind the library's back, so its Library Ref must stay
    the symbol in its file."""
    line = [("L1", "600R", "0603", "Laird", "XB1", "", "FERRITE BEAD 600 OHM 0603 1LN", C06)]
    now = SP.is_ferrite
    monkeypatch.setattr(SP, "is_ferrite", lambda *a, **k: False)
    old = _run(tmp_path, monkeypatch, line)["XB1"]
    assert (_drawn(old), old["symbol"]["ref"]) == (("ready", "L"), "Inductor")
    monkeypatch.setattr(SP, "is_ferrite", now)
    again = _run(tmp_path, monkeypatch, line)["XB1"]
    assert (again["status"], again["symbol"]["ref"], again["symbol"]["file"]) == ("ready", "Inductor", old["symbol"]["file"])
    assert not again.get("change"), again["change"]          # no rename to approve that its file does not have


@lite
def test_a_correction_in_the_bom_reaches_a_finished_part(tmp_path, monkeypatch):
    """A released part whose line now says it is another part is shown to a person, whatever the part search says."""
    first = [("C1", "10uF", "Capacitor_SMD:C_1206_3216Metric", "Kemet", "XC1", "CAP 10UF 10V X5R 1206", "", C12),
             ("C2", "10uF", "Capacitor_SMD:C_1206_3216Metric", "Kemet", "XC2", "CAP 10UF 10V X5R 1206", "", C12),
             ("L3", "600R", "Inductor_SMD:L_0603_1608Metric", "Laird", "XL3", "INDUCTOR 0603", "", C06)]
    assert {i["status"] for i in _run(tmp_path, monkeypatch, first).values()} == {"ready"}
    now = [(*first[0][:5], "CAP TANT 10UF 10V 1206", "", C12), (*first[1][:6], "CAP TANT 10UF 10V 1206", C12),
           (*first[2][:5], "FERRITE BEAD 600 OHM 0603", "", C06)]
    got = _run(tmp_path, monkeypatch, now)
    assert (got["XL3"].get("change") or {}).get("state") == "held", (got["XL3"]["status"], got["XL3"]["symbol"])
    c2 = got["XC2"]                                          # only the part search says it: held for that, and kept as built,
    assert c2["status"] == "held" and "'CAP TANT 10UF 10V 1206'" in str(c2["hold_reasons"]), c2["hold_reasons"]
    assert c2["symbol"]["ref"] == "Capacitor" and not c2.get("change"), c2     # under the Library Ref its file holds
    c1 = got["XC1"]                                          # no land for a tantalum given as a chip: nothing is built, and
    assert c1["status"] == "held" and "the BOM line changed (CAP 10UF" in str(c1["hold_reasons"]), c1["hold_reasons"]
    back = _run(tmp_path, monkeypatch, [first[0], *now[1:]])["XC1"]           # the released part is not lost by it
    assert (back["status"], back["symbol"]["ref"]) == ("ready", "Capacitor") and not back.get("change"), back


@lite
def test_a_search_that_fails_takes_nothing_back(tmp_path, monkeypatch):
    """A run whose part search fails lifts no hold the last answer raised and renames no released part."""
    part = ("R1", "100k", "Resistor_SMD:R_1206_3216Metric", "Bourns", "XR1", "RES 100K", "", C12)
    bead = ("L2", "600R", "0603", "Laird", "XB1", "", "FERRITE BEAD 600 OHM 0603 1LN", C06)
    assert _drawn(_run(tmp_path, monkeypatch, [part, bead])["XR1"]) == ("ready", "R_US")
    named = [(*part[:6], "TRIMMER 100K OHM 0.1W SMD", C12), bead]
    for fails in (False, True, True):
        got = _run(tmp_path, monkeypatch, named, fails=fails)
        assert got["XR1"]["status"] == "held", fails
        assert (got["XB1"]["status"], got["XB1"]["symbol"]["ref"]) == ("ready", L.FERRITE_SYMBOL), fails
        assert not got["XB1"].get("change"), got["XB1"]["change"]


@lite
def test_a_cell_respelled_while_the_search_fails_lifts_no_hold(tmp_path, monkeypatch):
    """The last answer is about the part number and the LCSC number, so it stands while those stay the same: a resistor held
    because its LCSC number is a 1k's was released by '0603' written out, or '10k' as '10K', in a run whose search failed."""
    import json
    from ecadlib.httpcache import Response
    hit = {"componentCode": "C22548", "componentModelEn": "RC0603FR-071KL", "componentBrandEn": "YAGEO", "componentSpecificationEn": "0603",
           "describe": "100mW Thick Film Resistors 75V ±1% 1kΩ 0603 Chip Resistor - Surface Mount ROHS"}
    down = []
    monkeypatch.setattr(P.JLCPCBSearch, "post", lambda self, keyword, size=10: Response(0, "", error="ConnectionError: down") if down else
                        Response(200, json.dumps({"code": 200, "data": {"componentPageInfo": {"total": 1, "list": [hit]}}})))

    def status(folder, value, footprint, mpn, fails, lcsc="C22548"):
        down[:] = [1] * fails
        (tmp_path / "b.csv").write_text(f"Designator,Qty,Value,Footprint,Manufacturer,MPN,LCSC\nR1,1,{value},{footprint},Yageo,{mpn},{lcsc}\n")
        it, = L.run(tmp_path / "b.csv", out=tmp_path / str(folder), sources=["standard"], providers=["jlcpcb_search"], cache=tmp_path / "cache",
                    rate=0, log=lambda *a, **k: None)
        return it["status"], "C22548" in " ".join(it["hold_reasons"])
    for n, (value, footprint, mpn) in enumerate((("10k", "R_0603_1608Metric", "RC0603FR-0710KL"), ("10K", "0603", "RC0603FR-0710KL"),
                                                 ("10k", "R_0603_1608Metric", ""))):
        assert status(n, "10k", "0603", mpn, False) == status(n, "10k", "0603", mpn, True) == ("held", True)
        for fails in (True, True, False):
            assert status(n, value, footprint, mpn, fails) == ("held", True), (n, fails)
        assert status(n, value, footprint, mpn, True, lcsc="C25804")[1] is False       # another number: nothing is known of it


@lite
def test_a_part_held_while_the_search_failed_is_built_when_it_answers(tmp_path, monkeypatch):
    """The hold says 'add a key and run again', so running again must be enough."""
    lines = [("R1", "10k", "Resistor_SMD:R_0603_1608Metric", "Yageo", "XR1", "", "RES 10K OHM 1% 1/10W 0603", C06),
             ("D2", "", "Diode_SMD:D_SOD-123", "onsemi", "XD2", "", "DIODE SCHOTTKY 40V 1A SOD123", "SOD-123"),
             ("R3", "10k", "Resistor_SMD:R_1206_3216Metric", "Yageo", "XA3", "", "RES ARRAY 4 RES 10K OHM 1206", C12)]
    assert {i["status"] for i in _run(tmp_path, monkeypatch, lines, fails=True).values()} == {"held"}
    again = {m: _drawn(i) for m, i in _run(tmp_path, monkeypatch, lines).items()}
    assert again == {"XR1": ("ready", "R_US"), "XD2": ("ready", "D_Schottky"), "XA3": ("held", "None")}


# ---- what is kept of an answer
class _Reply:
    ok, headers = True, {}

    def __init__(self, text, status=200):
        self.text, self.status_code = text, status


def _asked_twice(folder, url, first, second):
    """(the first get was good, the second one's text) for two gets of one URL whose answers are first and second: the
    second is the first again when the cache kept it."""
    from ecadlib.httpcache import CachedHTTP
    http, answers = CachedHTTP(folder, min_interval=0), [_Reply(first), _Reply(second)]
    http.s.request = lambda *a, **k: answers.pop(0)
    return http.get(url).ok, http.get(url).text


@lite
def test_a_broken_answer_is_not_kept_for_a_week(tmp_path):
    raw = "https://gitlab.com/kicad/libraries/kicad-footprints/-/raw/master/R.pretty/"
    part = '{"Product": {"ManufacturerProductNumber": "SS34"}}'
    land = '(footprint "R_0603"\n  (descr "a \\"(\\" in a name")\n  (pad "1" smd rect (at 0 0) (size 1 1)))\n'
    step = "ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
    n = 0
    for url, whole, broken in (("https://api.digikey.com/products/v4/search/SS34/productdetails", part, (part[:30], "null", "", "[1, 2")),
                               ("https://wmsc.lcsc.com/ftps/wm/product/detail?productCode=C1", part, (part[:30], "null", "")),
                               (raw + "R_0603.kicad_mod", land, (land[:60], land[:-3], "", "version https://git-lfs")),
                               (raw + "R_0603.step", step, (step[:40], "")),
                               ("https://modules.easyeda.com/key/0a1b", step, (step[:40], ""))):
        for text in broken:
            n += 1
            assert _asked_twice(tmp_path / f"c{n}", url, text, whole) == (False, whole), (url, text)
        n += 1
        assert _asked_twice(tmp_path / f"c{n}", url, whole, "never asked for") == (True, whole), url    # a whole one is kept
    page = "<html>a maker's page, cut or not: nobody can tell"
    assert _asked_twice(tmp_path / "page", "https://www.example.com/part/X", page, "never asked for") == (True, page)
    assert _asked_twice(tmp_path / "empty", "https://gitlab.com/api/v4/projects/1/repository/tree?page=9", "[]", "x") == (True, "[]")


@lite
def test_a_broken_answer_an_older_version_kept_is_not_served(tmp_path):
    import json
    from ecadlib.httpcache import CachedHTTP
    url, http = "https://easyeda.com/api/products/C1/components", CachedHTTP(tmp_path, min_interval=0)
    (tmp_path / f"{http._key('GET', url, None)}.json").write_text(json.dumps({"url": url, "status": 200, "text": '{"result": {"da'}))
    http.s.request = lambda *a, **k: _Reply('{"result": {}}')
    assert http.get(url).text == '{"result": {}}'


@lite
def test_an_endless_or_hanging_answer_is_given_up(tmp_path, monkeypatch):
    """A local server: whole answers are read as before; one that never ends or drips a byte now and then is an error of
    its own, and nothing of it is kept."""
    import http.server
    import threading
    import time
    from ecadlib import httpcache as HC
    stop = threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            try:
                if "whole" in self.path:
                    self.wfile.write(("Ω" * 70000).encode())
                while not stop.is_set() and "whole" not in self.path:
                    self.wfile.write(b"x" * (1 << 16) if "endless" in self.path else b"x")
                    self.wfile.flush()
                    time.sleep(0 if "endless" in self.path else 0.05)
            except OSError:                          # the client hung up
                pass

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        client, base = HC.CachedHTTP(tmp_path, min_interval=0), f"http://127.0.0.1:{srv.server_port}"
        client.s.trust_env = False
        assert client.get(base + "/whole.txt").ok and client.get(base + "/whole.txt").from_cache
        monkeypatch.setattr(HC, "ANSWER_BYTES", 1 << 20)
        big = client.get(base + "/endless")
        assert not big.ok and "larger than 1 MB" in big.error, big.error
        monkeypatch.setattr(HC, "ANSWER_SECONDS", 1)
        t = time.monotonic()
        slow = client.get(base + "/drip")
        assert not slow.ok and "did not end within 1 s" in slow.error and time.monotonic() - t < 10, slow.error
        assert len(list(tmp_path.glob("*.json"))) == 1
    finally:
        stop.set()
        srv.shutdown()


KEYS = {"digikey": ("DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET"), "mouser": ("MOUSER_API_KEY",),
        "nexar": ("NEXAR_CLIENT_ID", "NEXAR_CLIENT_SECRET")}


def _main_with_keys(folder, monkeypatch, provider, answer):
    """`ecadlib librarian` on three parts with one distributor's keys set and answer(url) for every request ->
    (what the terminal shows, review.md)."""
    import contextlib
    import io
    import requests
    from ecadlib import part_lookup as S
    folder.mkdir()
    for name in KEYS[provider]:
        monkeypatch.setenv(name, f"my-secret-{name}")
    monkeypatch.setattr(S.MouserSourcing, "RATE_WAIT", 0)
    monkeypatch.setattr(requests.Session, "request", lambda self, method, url, **k: answer(url))
    with open(folder / "bom.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([("Designator", "MPN", "Footprint"), *[(f"D{i}", f"XQ{i}4", "SMA") for i in (1, 2, 3)]])
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
        L.main([str(folder / "bom.csv"), "-o", str(folder / "lib"), "--sources", "standard", "--providers", provider,
                "--rate", "0", "--cache", str(folder / "cache")])
    for p in (folder / "lib").rglob("*"):
        assert not p.is_file() or b"my-secret" not in p.read_bytes(), f"a key is written in {p.name}"
    assert "my-secret" not in said.getvalue()
    return said.getvalue(), (folder / "lib" / "review.md").read_text(encoding="utf-8")


TOKEN = '{"access_token": "a-token", "expires_in": 600}'
MOUSER_NO = '{"Errors": [{"Code": "Invalid", "Message": "Invalid unique identifier."}], "SearchResults": null}'


@lite
def test_a_rejected_key_is_said_once_on_the_screen_and_in_the_review(tmp_path, monkeypatch):
    """A 401 to every request ended in '3 held' and named neither the distributor nor the key."""
    for provider, name, answer in (("digikey", "DigiKey", lambda url: _Reply("{}", 401)),
                                   ("nexar", "Nexar", lambda url: _Reply('{"error": "invalid_client"}', 400)),
                                   ("mouser", "Mouser", lambda url: _Reply(MOUSER_NO))):
        said, review = _main_with_keys(tmp_path / provider, monkeypatch, provider, answer)
        for text in (said, review):
            line = [x for x in text.splitlines() if "rejected your key" in x]
            assert len(line) == 1 and name in line[0] and f"ecadlib keys check {provider}" in line[0], text[-1500:]
        assert "fell back to a default" not in review


@lite
def test_only_a_refusal_of_the_key_blames_the_key(tmp_path, monkeypatch):
    """A part nobody lists, a spent allowance, an outage and a request that cannot be read say nothing of the key."""
    from ecadlib import fallbacks, httpcache as HC, part_lookup as S
    for name in sum(KEYS.values(), ()):
        monkeypatch.setenv(name, "my-secret")
    monkeypatch.setattr(S.MouserSourcing, "RATE_WAIT", 0)
    fallbacks.take()
    down = ("ConnectionError: HTTPSConnectionPool(host='api.mouser.com', port=443): Max retries exceeded with url: "
            "/api/v1/search/partnumber?apiKey=")                # no internet: the address names the key, the service does not
    from ecadlib import lookup_keys as K
    assert [K.refused("mouser", down + end) for end in ("***", "REDACTED", "")] == [""] * 3 and not K.refused("mouser", down[:-1])
    for i, (provider, status, text, blamed) in enumerate((
            *[(p, s, "{}", s in (401, 403)) for p in KEYS for s in (401, 403, 404, 429, 500, 400, 200)],
            ("mouser", 200, MOUSER_NO, True),
            ("mouser", 200, '{"Errors": [{"Code": "Invalid", "Message": "Invalid characters in the part number."}]}', False),
            ("nexar", 200, '{"errors": [{"message": "The current user is not authorized to access this resource."}]}', True),
            ("nexar", 200, '{"errors": [{"message": "You have exceeded your part limit of 0."}]}', False))):
        http = HC.CachedHTTP(tmp_path / str(i), min_interval=0)
        http.s.request = lambda method, url, **k: _Reply(TOKEN) if "token" in url else _Reply(text, status)
        source = {"digikey": P.DigiKey, "mouser": P.Mouser, "nexar": P.Nexar}[provider](http)
        for mpn in ("XQ14", "XQ24"):
            source.lookup({"mpn": mpn})
        said = fallbacks.take()
        assert len(said) == blamed and "my-secret" not in str(said), f"{provider} {status} {text}: {said}"


@lite
def test_twice_the_parts_is_not_four_times_the_line_search(tmp_path, monkeypatch):
    """Every part walked every BOM line, twice: 10,000 parts took two minutes in that alone."""
    from ecadlib import bom_triage as T
    asked, real = [0], T.placeholder_mpn

    def counted(s):
        asked[0] += 1
        return real(s)
    monkeypatch.setattr(T, "placeholder_mpn", counted)
    got = []
    for n in (60, 120):
        asked[0] = 0
        _run(tmp_path, monkeypatch, [(f"R{i}", f"{i}k", "0603", "Yageo", f"XR{i:04d}", "", "RES 10K OHM 1% 1/10W 0603", C06)
                                     for i in range(1, n + 1)], name=f"lib{n}")
        got.append(asked[0])
    assert got[1] < 2.5 * got[0], got


def test_a_part_is_paired_with_a_line_it_was_made_from():
    """Whatever is empty, repeated, spelt another way or not fitted: never another part's line, never none."""
    import random
    from ecadlib import altium365 as A365
    rnd, found = random.Random(1222), 0
    mpns, values = ("", None, "N/A", "TBD", "A1", "a1", "A-1", "A2"), ("", None, "10k", "10K", "N/A", "A1")
    lands = ("", None, "R_0603_1608Metric", "Resistor_SMD:R_0603_1608Metric", "R_0402_1005Metric (x)")
    for _ in range(150):
        lines = [{"designator": f"{rnd.choice('RCU')}{i}", "mpn": rnd.choice(mpns), "value": rnd.choice(values), "footprint": rnd.choice(lands),
                  "dnp": rnd.random() < .3} for i in range(rnd.randint(1, 9))]
        lines = [{k: v or "" for k, v in ln.items()} for ln in lines]
        rows = [{"local_footprint": rnd.choice(lands), "status": rnd.choice(("dnp (not fitted)", "unverified", None))} for _ in lines]
        at = {}
        with contextlib.redirect_stderr(io.StringIO()):
            items = A365.plan(lines, made_from=at)
        assert len(sum(at.values(), [])) == len(set(sum(at.values(), []))), at            # no line is two parts'
        for item in items:
            own = [lines[i] for i in at[item["name"]]], [rows[i] for i in at[item["name"]]]
            line, row = L._line_for(item, *own)
            n = next(i for i, ln in enumerate(own[0]) if ln is line)
            assert own[1][n] is row, (item, lines)
            found += len(own[0]) > 1
    assert found > 50
