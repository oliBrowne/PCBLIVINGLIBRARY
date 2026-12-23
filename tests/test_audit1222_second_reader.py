"""What the second readers of the joined audit fixes got released wrongly or lost (22 December 2026): a search that is
down on a later run, two links in one cell, an LCSC number of another kind of part, a ditto mark, a part number of
another kind, another reel of the same part. Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_second_reader"""
import csv
import json

from ecadlib import bom_triage as B, librarian as L, mpn_decode as MD, stdparts as SP
from ecadlib.httpcache import CachedHTTP, Response
from tests.fixtures_lite import lite

HEAD = ("Designator", "Qty", "Value", "Footprint", "MPN", "Manufacturer", "Description", "LCSC")
YAGEO_1K = ("RC0603FR-071KL", "YAGEO", "0603", "100mW Thick Film Resistors 75V ±1% 1kΩ 0603 Chip Resistor")
YAGEO_10K = ("RC0603FR-0710KL", "YAGEO", "0603", "100mW Thick Film Resistors 75V ±1% 10kΩ 0603 Chip Resistor")


class Net(CachedHTTP):
    """JLCPCB's part search with these listings {LCSC number: (part number, maker, package, text)}; down: no answer."""

    def __init__(self, d, listed, down=False):
        super().__init__(d, min_interval=0)
        self.listed, self.down = listed, down

    def request(self, method, url, body=None, headers=None, cache=True, timeout=None):
        if self.down or "jlcpcb.com" not in url:
            return Response(0, "", error="ConnectionError: down")
        want = json.loads(body)["keyword"].upper()
        rows = [{"componentCode": c, "componentModelEn": m, "componentBrandEn": b, "componentSpecificationEn": p, "describe": d}
                for c, (m, b, p, d) in self.listed.items() if want in (c, m)]
        return Response(200, json.dumps({"code": 200, "data": {"componentPageInfo": {"total": len(rows), "list": rows}}}))


def _run(tmp_path, monkeypatch, line, listed, down=False, head=HEAD, **k):
    """(status, hold reasons, log, plan item) of a list with this one line."""
    monkeypatch.setenv("ECADLIB_NO_ARCHIVE", "1")
    bom, said = tmp_path / "bom.csv", []
    with open(bom, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([head, line])
    it = L.run(bom, out=tmp_path / "out", libs=(), sources=["standard"], providers=["jlcpcb_search"], rate=0, rules={},
               http=Net(tmp_path / f"cache{len(list(tmp_path.glob('cache*')))}", listed, down),
               log=lambda *a, **kk: said.append(" ".join(map(str, a))), **k)[0]
    return it["status"], "\n".join(it.get("hold_reasons") or []), "\n".join(said), it


# ------------------------------------------------------------------ the part search is down on a later run

WRONG_NUMBER = {"C22548": YAGEO_1K, "C98220": YAGEO_10K}


def _r1(lcsc="C22548", desc="", mpn="RC0603FR-0710KL", maker="Yageo"):
    return ("R1", 1, "10k", "0603", mpn, maker, desc, lcsc)


@lite
def test_an_edited_description_does_not_release_a_wrong_order_number_while_the_search_is_down(tmp_path, monkeypatch):
    for n, part in enumerate(({}, {"mpn": "", "maker": ""})):
        d = tmp_path / str(n)
        d.mkdir()
        status, why, *_ = _run(d, monkeypatch, _r1(**part), WRONG_NUMBER)
        assert status == "held" and "C22548" in why, why
        status, why, said, _ = _run(d, monkeypatch, _r1(desc="Resistor 10k", **part), WRONG_NUMBER, down=True)
        assert "built again" in said and status == "held" and "C22548" in why, (said, why)


@lite
def test_a_wrong_order_number_stays_held_whatever_the_search_does(tmp_path, monkeypatch):
    got = [_run(tmp_path, monkeypatch, _r1(), WRONG_NUMBER, down)[0] for down in (False, True, True, False, True)]
    assert got == ["held"] * 5, got
    status, why, *_ = _run(tmp_path, monkeypatch, _r1(), WRONG_NUMBER, down=True, refresh=[])
    assert status == "held" and "C22548" in why, why


@lite
def test_a_held_part_of_an_older_ecadlib_keeps_the_hold_until_the_search_answers(tmp_path, monkeypatch):
    assert _run(tmp_path, monkeypatch, _r1(), WRONG_NUMBER)[0] == "held"
    path = tmp_path / "out" / "librarian_state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    for st in state.values():                         # as an older ecadlib wrote it: no answer kept, another build_rev
        if isinstance(st, dict) and "searched" in st:
            st.pop("searched"), st.pop("given", None), st.update(build_rev=5)
    path.write_text(json.dumps(state), encoding="utf-8")
    for desc in ("", "", "Resistor 10k"):
        status, why, *_ = _run(tmp_path, monkeypatch, _r1(desc=desc), WRONG_NUMBER, down=True)
        assert status == "held" and "C22548" in why, (desc, why)
    # the number is the line's part after all, and the search says so
    assert _run(tmp_path, monkeypatch, _r1(desc="Resistor 10k"), {"C22548": YAGEO_10K})[0] == "ready"


@lite
def test_a_right_part_is_built_again_offline_as_it_was(tmp_path, monkeypatch):
    assert _run(tmp_path, monkeypatch, _r1("C98220"), WRONG_NUMBER)[0] == "ready"
    status, why, said, _ = _run(tmp_path, monkeypatch, _r1("C98220", "Resistor 10k"), WRONG_NUMBER, down=True)
    assert "built again" in said and status == "ready", why
    assert "built again" not in _run(tmp_path, monkeypatch, _r1("C98220", "Resistor 10k"), WRONG_NUMBER)[2]


@lite
def test_the_kept_revision_is_asked_what_the_search_says(tmp_path, monkeypatch):
    """A released diode held because the search names another kind of diode stays held when its new build has no symbol and
    change control keeps the released one: the wrong symbol is still the released one."""
    line = ("D2", 1, "", "SMA", "ES1D-E3/61T", "Vishay", "Diode Zener", "")
    says = lambda t: {"C1": ("ES1D-E3/61T", "Vishay", "SMA", t)}
    status, _, _, it = _run(tmp_path, monkeypatch, line, says("200V 1A SMA Zener Diodes ROHS"))
    assert (status, it["source"]["symbol"]) == ("ready", "standard:D_Zener")
    plain = says("Diode Standard 200V 1A SMA General Purpose")
    status, why, *_ = _run(tmp_path, monkeypatch, line, plain)
    assert status == "held" and "plain diode" in why, (status, why)
    path = tmp_path / "out" / "librarian_state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    state["ES1D-E3/61T"]["build_rev"] = 5               # built by an older ecadlib: held, so built again
    path.write_text(json.dumps(state), encoding="utf-8")
    for _ in range(3):
        status, why, _, it = _run(tmp_path, monkeypatch, line, plain)
        assert (status, it["source"]["symbol"]) == ("held", "standard:D_Zener") and "plain diode" in why, (status, why)


# ------------------------------------------------------------------ two links in one cell

SHOP = "https://www.lcsc.com/product-detail/"


def _link(text, url="https://x.example/p"):
    return f"[{text}]({url})"


@lite
def test_two_linked_part_numbers_hold_like_the_same_two_typed(tmp_path, monkeypatch):
    for n, between in enumerate((",", ", ", " / ", "\n", "")):
        d = tmp_path / str(n)
        d.mkdir()
        cell = _link("RC0603FR-0710KL") + between + _link("RC0603FR-071KL", "https://y.example/q")
        status, why, *_ = _run(d, monkeypatch, ("R1,R2", 2, "", "0603", cell, "Yageo", "", ""), {}, down=True)
        assert status == "held" and "RC0603FR-071KL" in why, (between, status, why)


def test_every_link_of_a_cell_is_read():
    for field, cell, want in (
            ("mpn", _link("A1") + _link("B2"), "A1,B2"),
            ("lcsc", f"{SHOP}C98220.html,{SHOP}C22548.html", "C98220,C22548"),
            ("lcsc", f"{_link('page', SHOP + 'C98220.html')}, {_link('C22548')}", "C98220, C22548"),
            ("lcsc", f"{SHOP}x_TDK-C4532X7R1C226MT000N_C342632.html?s=C111111", "C342632"),
            ("datasheet", _link("a", "https://x.example/a.pdf") + ", " + _link("b", "https://x.example/b.pdf"), "https://x.example/a.pdf"),
            ("mpn", _link("BC547", "https://en.wikipedia.org/wiki/BC548_(transistor)"), "BC547"),
            ("description", f"see {_link('the note')} first", f"see {_link('the note')} first")):
        assert B._linked(field, cell) == want, (field, cell, B._linked(field, cell))


# ------------------------------------------------------------------ the LCSC number of another kind of part

KINDS = {
    "C1001": YAGEO_10K,
    "C1002": ("0603WAF1002T5E", "UNI-ROYAL", "0603", "10kΩ ±1% 0603"),
    "C1003": ("LM358DR", "Texas Instruments", "SOIC-8", "2 1.1MHz 0.3V/us SOIC-8 Operational Amplifier ROHS"),
    "C1004": ("PZ254V-11-04P", "XFCN", "Plugin,P=2.54mm", "1x4P 2.54mm Straight Pin Header ROHS"),
    "C1005": ("BZT52C5V1", "Diodes Incorporated", "SOD-123", "5.1V 500mW SOD-123 Zener Diodes ROHS"),
    "C1009": ("SRN4018-1R0M", "Bourns", "SMD,4x4mm", "4A 1uH ±20% 18mΩ SMD,4x4mm Power Inductors ROHS"),
    "C1010": ("GZ1608D121TF", "Sunlord", "0603", "120Ω@100MHz 0603 Ferrite Beads ROHS"),
    "C1011": ("AO3400A", "Alpha & Omega Semicon", "SOT-23", "30V 5.8A 1.4W 28mΩ@10V N Channel SOT-23 MOSFETs ROHS"),
    "C1014": ("CC0603KRX7R9BB104", "YAGEO", "0603", "50V 100nF X7R ±10% 0603 Multilayer Ceramic Capacitors MLCC - SMD/SMT ROHS"),
    "C1015": ("NOTEXT-1", "Acme", "0603", "")}
R, R_BARE = ("R1", "10k", "RC0603FR-0710KL", "Yageo", ""), ("R1", "10k", "", "", "")
C, C_BARE = ("C1", "100nF", "CC0603KRX7R9BB104", "Yageo", ""), ("C1", "100nF", "", "", "")
COIL, BEAD = ("L1", "1uH", "LQM18PN1R0MFHD", "Murata", "Inductor 1uH"), ("FB1", "120R", "BLM18PG121SN1D", "Murata", "Ferrite bead")


def _numbered(tmp_path, monkeypatch, line, lcsc, n=[0]):
    n[0] += 1
    d = tmp_path / str(n[0])
    d.mkdir()
    ref, value, mpn, maker, desc = line
    return _run(d, monkeypatch, (ref, 1, value, "0603", mpn, maker, desc, lcsc), KINDS)[:2]


@lite
def test_the_number_of_another_kind_of_part_holds(tmp_path, monkeypatch):
    for line in (R, R_BARE, C, C_BARE, COIL, BEAD):
        for wrong in ("C1003", "C1004", "C1005", "C1011"):
            status, why = _numbered(tmp_path, monkeypatch, line, wrong)
            assert status == "held" and (wrong in why or KINDS[wrong][3][:30] in why), (line, wrong, status, why)
            assert "Texas Instruments for this part number" not in why, why         # LM358DR's maker lists no resistor
    for line, wrong in ((COIL, "C1010"), (BEAD, "C1009")):                          # a bead is no coil
        status, why = _numbered(tmp_path, monkeypatch, line, wrong)
        assert status == "held" and wrong in why, (line, wrong, status, why)


@lite
def test_an_equivalent_or_a_listing_without_words_does_not_hold(tmp_path, monkeypatch):
    for line, right in ((R, "C1001"), (R_BARE, "C1001"), (R_BARE, "C1002"), (C, "C1014"), (C_BARE, "C1014"), (R_BARE, "C1015")):
        status, why = _numbered(tmp_path, monkeypatch, line, right)
        assert status == "ready", (line, right, why)
    for line, right in ((BEAD, "C1010"), (COIL, "C1009")):         # another maker's bead or coil is not called another kind
        assert "fix the BOM's LCSC number" not in _numbered(tmp_path, monkeypatch, line, right)[1]


# ------------------------------------------------------------------ another reel of the same part

def test_another_reel_is_the_same_part():
    for a, b in (("2N7002-7-F", "2N7002-13-F"), ("DMG2305UX-7", "DMG2305UX-13"), ("SMAJ5.0A-13-F", "SMAJ5.0A-7-F"),
                 ("BAT54S,215", "BAT54S,235"), ("74HC595D,118", "74HC595D,112"), ("PMEG3010EJ,115", "PMEG3010EJ,135"),
                 ("MMBT3904LT1G", "MMBT3904LT3G"), ("NCP1117ST33T3G", "NCP1117ST33T1G"), ("BAT54LT1G", "BAT54LT3G"),
                 ("ES1D-E3/61T", "ES1D-E3/5AT"), ("SS34-E3/57T", "SS34-E3/9AT"), ("SMBJ5.0A-E3/52", "SMBJ5.0A-E3/5B"),
                 ("AD8605ARTZ-REEL7", "AD8605ARTZ-R2")):
        assert MD.listing_differs({"mpn": a}, b) == "" == MD.listing_differs({"mpn": b}, a), (a, b)
    for a, b in (("NCP1117ST33T3G", "NCP1117ST50T3G"), ("BAT54S,215", "BAT54C,215"), ("74HC595D,118", "74HC595PW,118"),
                 ("ES1D-E3/61T", "ES1J-E3/61T"), ("SMAJ5.0A-13-F", "SMAJ5.0CA-13-F"), ("AD8605ARTZ-REEL7", "AD8606ARTZ-REEL7"),
                 ("AMS1117-3.3", "AMS1117-5.0"), ("PZ254V-11-04P", "PZ254V-11-07P")):
        assert MD.listing_differs({"mpn": a}, b), (a, b)


# ------------------------------------------------------------------ a mark for "the same as above"

MARKS = ['"', "''", "''''", '-"-', '" "', "\u3003", "\u201d", "\u2191", "^", ",,", "\u540c\u4e0a", "ditto", "Ditto.", "idem",
         "same", "same as above", "as above", "(see above)"]
PLAIN = ["-", "--", ".", "*", ",", "n/a", "generic", "std", "RES", "Resistor", "Res1", "R_US", "ANY (within parameters)", "R0603"]


def test_a_ditto_mark_in_the_part_number_cell_holds_the_line_and_is_quoted():
    hold = lambda cell: SP.cell_hold("R", "number", "part number cell", cell, ("R_0603_1608Metric",))
    for cell in MARKS:
        assert repr(cell) in (hold(cell) or ""), cell
    for cell in PLAIN:
        assert not B.DITTO.fullmatch(cell) and hold(cell) is None, cell


@lite
def test_a_line_with_the_mark_is_held(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_NO_ARCHIVE", "1")
    bom = tmp_path / "bom.csv"
    bom.write_text('Designator,Value,Footprint,Manufacturer,MPN\nC1,100nF,0603,Murata,GRM188R71H104KA93D\n'
                   'C2,1uF,0603,Murata,""""\nR1,10k,0603,,\nR2,4k7,0603,,same as above\n', encoding="utf-8")
    items = L.run(bom, out=tmp_path / "out", sources=["standard"], offline=True, cache=tmp_path / "cache", log=lambda *a, **k: None)
    got = {next(p["value"] for p in i["parameters"] if p["name"] == "Value"): i for i in items}
    assert got["10k"]["status"] == "ready", got["10k"]["hold_reasons"]
    for value, cell in (("1uF", '"'), ("4k7", "same as above")):
        assert got[value]["status"] == "held" and repr(cell) in " ".join(got[value]["hold_reasons"]), got[value]


# ------------------------------------------------------------------ a part number of another kind than the designator's

def test_a_part_number_of_another_kind_holds_the_line():
    """'10k' at R1 with Murata's GRM188R71H104KA93D (100 nF) was released as that resistor, with the capacitor's number."""
    cap, res, link = "GRM188R71H104KA93D", "RC0603FR-0710KL", "RC0603JR-070RL"
    for ref, value, mpn, held in (
            ("R1", "10k", cap, True), ("R1, R2", "10k", cap, True), ("C1", "100nF", res, True), ("D1", "RED", res, True),
            ("D1", "LED", cap, True), ("L1", "10uH", cap, True), ("U1", "LM358", res, True), ("Q1", "2N7002", cap, True),
            ("R1", "10k", res, False), ("C1", "100nF", cap, False), ("L1", "0R", link, False), ("D1", "0R", link, False),
            ("JP1", "bridge", link, False), ("J1", "10k", res, False), ("FB1", "10k", res, False), ("C7", "10k", res, False),
            ("L1", "", cap, False), ("R1/C1", "100", res, False), ("", "100nF", res, True)):
        line = {"designator": ref, "value": value, "mpn": mpn, "footprint": "0603"}
        MD.fill_lines([line])
        assert bool(line.get("bom_hold")) is held and (not held or mpn in line["bom_hold"]), line
