"""A second librarian run on the same folder must not leave a part on what it was built from the first time when that is
another now (stress test 2026-12-22, round two): the BOM line's description or maker, the content of the user's own
library, a check that an error stopped. The fingerprint (librarian._fingerprint) holds none of these."""
import json

from ecadlib import librarian as L, providers as P, stdparts as SP
from ecadlib.eval.scoreboard import built_pins
from ecadlib.kicad_index import KiCadIndex
from tests.fixtures_lite import lite

HEAD = "Designator,Qty,Value,Footprint,MPN,Manufacturer,Description\n"
ES1D = {"ES1D-E3/61T": ("Vishay", "DO-214AC, SMA", "DIODE STANDARD 200V 1A DO214AC")}
UNSAID = {"ES1D-E3/61T": ("Vishay", "DO-214AC, SMA", "DIODE 200V 1A DO214AC")}      # a listing that does not say which kind
LINE = "D1,1,,,ES1D-E3/61T,Vishay,{}\n"


def _search(monkeypatch, parts):
    """DigiKey as it answers for parts {number: (maker, package, description)}; {}: no key set."""
    def lookup(self, line):
        m = (line.get("mpn") or "").strip()
        r = P.SourceResult("digikey", mpn=m)
        r.found = m in parts
        if r.found:
            r.manufacturer, r.package, d = parts[m]
            r.extra.update(description=d, makers=[r.manufacturer])
        return r
    monkeypatch.setattr(P.DigiKey, "lookup", lookup)
    monkeypatch.setattr(P.DigiKey, "configured", lambda self: bool(parts))


def _run(d, row, libs=(), out="out"):
    said = []
    (d / "bom.csv").write_text(HEAD + row, encoding="utf-8")
    item = L.run(d / "bom.csv", libs=libs, out=d / out, sources=["standard"], offline=True, cache=d / "cache", rules={},
                 providers=["digikey"], log=said.append)[0]
    return item, "\n".join(said)


@lite
def test_a_corrected_description_draws_the_symbol_again(tmp_path, monkeypatch):
    _search(monkeypatch, UNSAID)
    was, _ = _run(tmp_path, LINE.format("DIODE ZENER 5.1V"))
    assert was["status"] == "ready" and was["source"]["symbol"] == "standard:D_Zener", was["hold_reasons"]
    now, said = _run(tmp_path, LINE.format("DIODE STANDARD 200V 1A DO214AC"))
    assert "its description in the BOM changed: built again" in said and now["source"]["symbol"] == "standard:D", now["source"]
    assert now["status"] == "ready" and "symbol graphics changed" in said, (now["hold_reasons"], said)     # change control says it
    same, said = _run(tmp_path, LINE.format("diode  standard 200V 1A DO214AC"))              # spaces and case: the same words
    assert "built again" not in said and same["source"]["symbol"] == "standard:D", said


@lite
def test_a_part_that_did_not_change_is_not_built_again(tmp_path, monkeypatch):
    _search(monkeypatch, ES1D)
    row = LINE.format("DIODE STANDARD 200V 1A DO214AC")
    assert _run(tmp_path, row)[0]["status"] == "ready"
    built = []
    real = L.Run.resolve
    monkeypatch.setattr(L.Run, "resolve", lambda self, it, *a, **k: built.append(it["name"]) or real(self, it, *a, **k))
    again, said = _run(tmp_path, row)
    assert again["status"] == "ready" and not built and "built again" not in said, (built, said)
    _run(tmp_path, row.replace("Vishay", "Onsemi"))                 # another maker: another listing may be this part's
    assert built == ["ES1D-E3/61T"], built


SYMBOL = '''(symbol "%s" (in_bom yes) (on_board yes)
 (property "Reference" "U" (at 0 5 0) (effects (font (size 1.27 1.27))))
 (property "Value" "%s" (at 0 -5 0) (effects (font (size 1.27 1.27))))
 (property "Footprint" "My:P2" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))
 (symbol "%s_1_1"
  (pin passive line (at -5.08 0 0) (length 2.54) (name "%s" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
  (pin passive line (at 5.08 0 180) (length 2.54) (name "%s" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))))'''
CHILD = '''(symbol "%s" (extends "BASE")
 (property "Reference" "U" (at 0 5 0) (effects (font (size 1.27 1.27))))
 (property "Value" "%s" (at 0 -5 0) (effects (font (size 1.27 1.27))))
 (property "Footprint" "My:P2" (at 0 0 0) (effects (font (size 1.27 1.27)) hide)))'''
LAND = ('(footprint "P2" (version 20240108) (generator "x") (layer "F.Cu") (attr smd)\n'
        ' (pad "1" smd rect (at -%s 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask"))\n'
        ' (pad "2" smd rect (at %s 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask")))')


def _library(d, symbols, x="1"):
    (d / "klib" / "My.pretty").mkdir(parents=True, exist_ok=True)
    (d / "klib" / "My.pretty" / "P2.kicad_mod").write_text(LAND % (x, x), encoding="utf-8")
    (d / "klib" / "My.kicad_sym").write_text('(kicad_symbol_lib (version 20231120) (generator "x")\n' + "\n".join(symbols) + ")",
                                             encoding="utf-8")
    return [d / "klib"]


@lite
def test_a_fix_in_the_users_own_library_is_taken(tmp_path, monkeypatch):
    _search(monkeypatch, {})
    row = "U1,1,XYZ1234,My:P2,XYZ1234,Acme,Sensor\n"
    crossed, right = ("OUT", "VDD"), ("VDD", "OUT")
    whole = lambda pins: [SYMBOL % (("XYZ1234",) * 3 + pins)]
    child = lambda pins: [CHILD % ("XYZ1234", "XYZ1234"), SYMBOL % (("BASE",) * 3 + pins)]      # the pins are the parent's
    for name, lib in (("whole", whole), ("child", child)):
        item, _ = _run(tmp_path, row, _library(tmp_path, lib(crossed)), out=name)
        assert dict(built_pins(tmp_path / name, item)) == {"1": "OUT", "2": "VDD"}, (name, item["hold_reasons"])
        item, said = _run(tmp_path, row, _library(tmp_path, lib(right)), out=name)
        assert "the symbol My:XYZ1234 in your library changed: built again" in said, (name, said)
        assert dict(built_pins(tmp_path / name, item)) == {"1": "VDD", "2": "OUT"}, name
        assert "built again" not in _run(tmp_path, row, [tmp_path / "klib"], out=name)[1], name
        _, said = _run(tmp_path, row, _library(tmp_path, lib(right), x="1.2"), out=name)
        assert "the footprint My:P2 in your library changed: built again" in said, (name, said)
        assert "(at -1.2 0)" in (tmp_path / name / json.loads((tmp_path / name / "librarian_state.json").read_text(
            encoding="utf-8"))["XYZ1234"]["footprint"]["kicad_mod"]).read_text(encoding="utf-8"), name


@lite
def test_the_content_of_a_library_item_is_its_own(tmp_path):
    lib = lambda *names: _library(tmp_path, [SYMBOL % ((n,) * 3 + ("A", "B")) for n in names])
    one = KiCadIndex(lib("AAA", "BBB")).content("symbol", "My:AAA")
    assert one and one == KiCadIndex(lib("CCC", "AAA")).content("symbol", "My:AAA")        # another symbol of the file changed
    assert KiCadIndex(lib("AAA")).content("symbol", "My:NONE") == "" == KiCadIndex(lib("AAA")).content("footprint", "My:NONE")
    ring = [CHILD.replace("BASE", "TWO") % ("ONE", "ONE"), CHILD.replace("BASE", "ONE") % ("TWO", "TWO")]
    assert KiCadIndex(_library(tmp_path, ring)).content("symbol", "My:ONE")                 # symbols that extend each other


@lite
def test_a_part_whose_checks_an_error_stopped_is_tried_again(tmp_path, monkeypatch):
    _search(monkeypatch, {})
    calls, cut, real = [], L.checks_cut_short, L.Run.resolve

    def resolve(self, it, *a, **k):
        st = real(self, it, *a, **k)
        calls.append(it["name"])
        if len(calls) == 1:                                       # the first run: the connection drops after the symbol
            cut(st, (None, None), "kicad", OSError("connection reset"))
        return st
    monkeypatch.setattr(L.Run, "resolve", resolve)
    row = "R1,1,10k,0603,,,\n"
    first, _ = _run(tmp_path, row)
    assert first["status"] == "held" and "OSError" in first["hold_reasons"][0], first["hold_reasons"]
    again, said = _run(tmp_path, row)
    assert again["status"] == "ready" and "an error stopped its checks last time (kicad: OSError): built again" in said, said


def test_the_kind_of_diode_a_text_names():
    for text, kinds in (("DIODE ZENER 5.1V 500MW SOD123", {"D_Zener"}), ("DIODE SCHOTTKY 40V 1A SMA", {"D_Schottky"}),
                        ("Schottky Diodes & Rectifiers", {"D_Schottky"}), ("TVS DIODE 5VWM 9.2VC", {"D_TVS"}),
                        ("DIODE STANDARD 200V 1A DO214AC", {"D"}), ("DIODE GEN PURP 100V 200MA SOD123", {"D"}), ("DIODE STD 75V", {"D"}),
                        ("Rectifiers 1A 40V", {"D", "D_Schottky"}), ("Switching Diode 100V", {"D", "D_Schottky"}),
                        ("Diode 1A", set()), ("SBR 40V 3A", set()), ("standard recovery", set()), ("", set())):
        assert SP.diode_words(text) == kinds, (text, SP.diode_words(text))


@lite
def test_a_line_and_a_listing_that_name_two_kinds_are_held(tmp_path, monkeypatch):
    for i, (said, listed, ready) in enumerate((
            ("DIODE ZENER 5.1V", "DIODE STANDARD 200V 1A DO214AC", False), ("DIODE STANDARD 200V", "DIODE ZENER 5.1V DO214AC", False),
            ("Schottky rectifier", "DIODE STANDARD 200V 1A DO214AC", False), ("Rectifier 1A", "DIODE ZENER 5.1V DO214AC", False),
            ("Rectifier 1A", "DIODE SCHOTTKY 40V 1A DO214AC", True), ("Rectifier 1A", "DIODE STANDARD 200V 1A DO214AC", True),
            ("Diode", "DIODE ZENER 5.1V DO214AC", True))):
        _search(monkeypatch, {"ES1D-E3/61T": ("Vishay", "DO-214AC, SMA", listed)})
        item, _ = _run(tmp_path, LINE.format(said), out=str(i))
        assert (item["status"] == "ready") == ready, (said, listed, item["source"], item["hold_reasons"])


def test_a_symbol_of_another_member_of_the_family_is_said():
    st = lambda src: {"symbol": {"source": src}}
    clash = lambda src, listed="", bom="": L.symbol_clash(st(src), {"src_description": listed}, {"description": bom})
    assert "a Zener's but the BOM description 'DIODE STANDARD 200V' names a plain diode" in clash("standard:D_Zener", bom="DIODE STANDARD 200V")
    assert "a plain diode's but the part search description" in clash("kicad:Device:D", listed="DIODE SCHOTTKY 40V 1A")
    assert "names a resettable fuse" in clash("standard:Fuse", listed="PTC RESET FUSE 30V 500MA 1206")
    assert "names a plain fuse" in clash("standard:Polyfuse", listed="FUSE BOARD MNT 1A 63V 0603")
    for src, text in (("standard:D_Zener", "Zener diode"), ("standard:D_TVS_Bidirectional", "TVS DIODE 24V"), ("standard:D", "Rectifier 1A"),
                      ("standard:Polyfuse", "PTC RESET FUSE 30V"), ("standard:Fuse", "FUSE 1A 63V, non-resettable"), ("kicad:Diode:1N4148W", "DIODE ZENER")):
        assert clash(src, listed=text) is None is clash(src, bom=text), (src, text)
