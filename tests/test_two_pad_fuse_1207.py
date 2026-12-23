"""A fuse read from its datasheet (1000-part run 2026-12-06: 0451002.MRL, 0154002.DRT): the drawing numbers neither
terminal and prints no pin list, as a fuse has no polarity. Such a part was held "no symbol: the datasheet read gives
no pin list". Now a part that the BOM's designator (F) AND the part search's description both call a fuse gets the
generic Fuse / Polyfuse symbol on a land built from the read of exactly two separate SMD pads, numbered 1 and 2; the
land still needs its independent confirmation to be released.
The first try at this (2026-12-06) was taken out after review: its test also took fuse HOLDERS and CLIPS. So most of
this file is what must STAY held: a holder, clip, block, cover, cap, kit or accessory; a diode, LED, polarised capacitor
or TVS under any designator; three or more pads; joined pads; a read that marks a polarity; a part only the BOM or
only the read calls a fuse; a land nothing independent confirms; a PDF that does not name the part.
Plain functions, no pytest needed: python3 -m tests.run_all test_two_pad_fuse_1207"""
import copy
import re

from ecadlib import datasheet as D, librarian as L
from tests.fixtures_lite import lite
from tests.test_two_pad_numbering_1207 import FUSE, PKG, URL, _chip, _dim, _pad, _table

QUIET = lambda *a, **k: None


def _land_look(ext):
    """What a separate look (drawing_read) copies from the maker's land drawing, when the read took its numbers right."""
    pkg = ext["package"]
    land, pads = pkg.get("land"), (pkg.get("pad_table") or {}).get("pads") or []
    w, h, apart = (land["pad_length"], land["pad_width"], 2 * land["pad_center"]) if land else \
        (pads[0]["w"], pads[0]["h"], abs(pads[1]["x"] - pads[0]["x"]))
    dims = [dict(kind=k, axis=a, value=v, min=None, max=None, text=str(v), sure=True)
            for k, a, v in (("pad_size", "horizontal", w), ("pad_size", "vertical", h), ("centres", "horizontal", apart))]
    return {"status": "read", "why": "", "pages": [4], "outlines": [], "lands": [
        dict(page=4, title="Recommended pad layout", for_part="yes", pads_drawn=2, generic=False, unit="mm", dims=dims)]}


class _Reader:
    cfg, estimate_only, model, offline, key, assistant = {}, False, "m", False, "k", None

    def __init__(self, look=None):
        self.look = look or {"status": "none", "why": "no page looks like a land drawing", "pages": [], "lands": [], "outlines": []}

    def drawings(self, job, package=None):
        """Pads built from a read wait for this look (librarian.Run.kicad_land_drawn)."""
        return self.look


LAND_TEXT = {"mode": "auto", "status": "agreed", "checks": [
    {"source": "pdf land text", "against": "the land drawing's printed numbers (PDF page 4)", "status": "agreed",
     "compared": ["land"], "agreed": ["pad length 1.96", "gap 2.95", "pad width 3.15"], "disagreed": [],
     "not_compared": []}]}


def _fake_src(ext, cc, review=(), look=True):
    def src(self, st, item, ln, row, kind, mpn, fp_name, sym_name):
        self.reader = _Reader(_land_look(ext) if look else None)
        said = L.two_pad_said(item, ln, row, mpn)       # as src_datasheet asks it: the BOM line and the part search
        res = D.process(copy.deepcopy(ext), mpn, URL, two_pad=said)
        res["needs_review"] += list(review)
        res["sidecar"]["pdf"] = {"url": URL, "where": "BOM"}
        if cc:
            res["cross_check"] = copy.deepcopy(cc)
        job = {"url": URL, "where": "BOM", "part": mpn, "name": item["name"], "data": b"%PDF-1.4", "two_pad": said,
               "search_description": str(row.get("src_description") or "")}
        self.put_datasheet(st, res, job, fp_name, sym_name)
    return src


def _run(tmp_path, monkeypatch, line, ext, said=FUSE, pkg=PKG, cc=LAND_TEXT, review=(), look=True):
    """One BOM line through the librarian with the datasheet read `ext`; said / pkg: the part search's description and
    package for it (None: the part search knows nothing of the part). look: a separate look at the drawing finds its land."""
    from ecadlib import bom_triage as T
    real = T.triage

    def fake(lines, *a, **k):
        rows = real(lines, *a, **k)
        for r in rows:
            if said is not None:
                r.update(src_package=pkg or "", src_package_from="digikey", src_description=said, src_description_from="digikey")
        return rows
    monkeypatch.setattr(T, "triage", fake)
    monkeypatch.setattr(L.Run, "src_datasheet", _fake_src(ext, cc, review, look))
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "bom.csv").write_text("Designator,Qty,Value,Footprint,MPN,Manufacturer,Description\n" + line + "\n",
                                      encoding="utf-8")
    items = L.run(tmp_path / "bom.csv", out=tmp_path / "out", sources=["datasheet"], offline=True,
                  cache=tmp_path / "cache", rules={}, log=QUIET)
    assert len(items) == 1
    return items[0]


def _tried(it):
    return " | ".join(str(t) for t in (it.get("librarian") or {}).get("tried") or ())


def _held_without_symbol(it):
    src = it.get("source") or {}
    assert it["status"] == "held" and not src.get("symbol"), (src, it.get("hold_reasons"), _tried(it))
    assert "no symbol: the datasheet read gives no pin list" in _tried(it), _tried(it)


def _held_unbuilt(it):
    """Held with nothing written: for its pin list, or (a pad table left unnumbered) for its pad numbers."""
    src = it.get("source") or {}
    assert it["status"] == "held" and not src.get("symbol") and not src.get("footprint"), (src, it.get("hold_reasons"), _tried(it))
    assert "no symbol: the datasheet read gives no pin list" in _tried(it) or \
        "unresolved: pad numbering (pads not numbered on the drawing)" in _tried(it), _tried(it)


def _pads_built(tmp_path, it):
    f = (it.get("footprint") or {}).get("kicad_mod") or ""
    mods = list((tmp_path / "out").rglob("*.kicad_mod"))
    assert mods, "no footprint written"
    text = mods[0].read_text(encoding="utf-8")
    # (copper pads: a wide pad's paste windows are pads with no number and no copper layer)
    return sorted(m.group(1) for m in re.finditer(r'\(pad\s+"([^"]*)"\s+\w+[^\n]*', text) if ".Cu" in m.group(0)), f


@lite
def test_a_fuse_with_no_pin_list_gets_the_fuse_symbol_and_is_released_on_the_land_text(tmp_path, monkeypatch):
    it = _run(tmp_path, monkeypatch, "F4,1,,,0451002.MRL,Littelfuse,", _chip())
    src = it.get("source") or {}
    assert src.get("symbol") == "standard:Fuse", (src, _tried(it))
    assert str(src.get("footprint")).startswith("datasheet:"), src
    # the read built the footprint, and that is what is confirmed; the symbol is not the read's
    assert "datasheet reader output (footprint) confirmed: footprint agrees with the land drawing's printed numbers" in _tried(it), _tried(it)
    assert "datasheet: the generic Fuse symbol: the datasheet numbers no pins" in _tried(it), _tried(it)
    assert it["status"] == "ready", (it.get("hold_reasons"), _tried(it))
    assert _pads_built(tmp_path, it)[0] == ["1", "2"]
    sym = next((tmp_path / "out").rglob("*.kicad_sym"), None)          # the KiCad library's symbol: two pins, 1 and 2
    if sym is not None:
        text = sym.read_text(encoding="utf-8")
        assert sorted(re.findall(r'\(number "([^"]+)"', text)) == ["1", "2"], text[:400]
    review = " | ".join(str(r) for r in (it.get("librarian") or {}).get("review") or ())
    assert "symbol: the generic Fuse symbol" in review, review
    assert "pins missing" not in review and "pin table has 0" not in review, review     # said once, as what was done


@lite
def test_a_resettable_fuse_gets_the_polyfuse_symbol(tmp_path, monkeypatch):
    it = _run(tmp_path, monkeypatch, "F6,1,,,1206L050YR,Littelfuse,", _chip(), said="PTC RESET FUSE 6V 500MA SMD",
              pkg="2-SMD")
    assert (it.get("source") or {}).get("symbol") == "standard:Polyfuse", (it.get("source"), _tried(it))
    assert it["status"] == "ready", (it.get("hold_reasons"), _tried(it))
    # review 2026-12-07: a size the part search names (1206) is never compared with a land read from the datasheet
    # (this read is the 6.1 x 2.69 mm 451's): held, with the symbol given all the same
    it = _run(tmp_path / "sized", monkeypatch, "F6,1,,,1206L050YR,Littelfuse,", _chip(), said="PTC RESET FUSE 6V 500MA 1206",
              pkg="1206 (3216 Metric)")
    assert (it.get("source") or {}).get("symbol") == "standard:Polyfuse", (it.get("source"), _tried(it))
    assert it["status"] == "held" and any("the datasheet read (with the generic Polyfuse symbol)" in h
                                          for h in it.get("hold_reasons") or ()), (it.get("hold_reasons"), _tried(it))


@lite
def test_a_fuse_in_its_holder_with_two_unnumbered_pads_is_built_with_pads_1_and_2(tmp_path, monkeypatch):
    it = _run(tmp_path, monkeypatch, "F5,1,,,0154002.DRT,Littelfuse,", _table(), pkg="2-SMD, Square End Block with Holder")
    src = it.get("source") or {}
    assert src.get("symbol") == "standard:Fuse" and str(src.get("footprint")).startswith("datasheet:"), (src, _tried(it))
    assert _pads_built(tmp_path, it)[0] == ["1", "2"]
    assert it["status"] == "ready", (it.get("hold_reasons"), _tried(it))
    review = " | ".join(str(r) for r in (it.get("librarian") or {}).get("review") or ())
    assert "pad numbers: the drawing numbers neither pad" in review, review
    assert "symbol: the generic Fuse symbol" in review, review
    assert "pads with no pin" not in review and "pin numbers not checked" not in review, review   # answered by that line


@lite
def test_a_fuse_whose_land_nothing_independent_confirms_stays_held(tmp_path, monkeypatch):
    for i, cc in enumerate((None, dict(LAND_TEXT, status="unchecked"), dict(LAND_TEXT, status="self-checked"),
                            dict(LAND_TEXT, unresolved=["terminal dimensions of the holder (not drawn)"]),
                            # the assistant's own second look at the same pages: self-checked (crosscheck.run), no source
                            dict(LAND_TEXT, status="self-checked",
                                 checks=[dict(LAND_TEXT["checks"][0], same_pages="your assistant's own second read")]))):
        it = _run(tmp_path / str(i), monkeypatch, "F4,1,,,0451002.MRL,Littelfuse,", _chip(), cc=cc, look=False)
        assert (it.get("source") or {}).get("symbol") == "standard:Fuse", (i, _tried(it))
        assert it["status"] == "held", (i, it.get("hold_reasons"))
        assert any("datasheet reader output" in str(h) for h in it.get("hold_reasons") or ()), (i, it.get("hold_reasons"))


@lite
def test_a_fuse_read_from_a_pdf_that_does_not_name_it_stays_held(tmp_path, monkeypatch):
    flag = "0451002.MRL.pdf saved by your assistant (datasheet/assistant/pdfs) doesn't mention 0451002.MRL (it was taken " \
           "on its file name): check it is this part's datasheet"
    it = _run(tmp_path, monkeypatch, "F4,1,,,0451002.MRL,Littelfuse,", _chip(), review=[flag])
    assert it["status"] == "held", it.get("hold_reasons")
    assert any("a person confirms the PDF read is this part's" in str(h) for h in it.get("hold_reasons") or ()), it.get("hold_reasons")


@lite
def test_a_holder_clip_block_cover_or_kit_with_a_perfect_two_pad_read_stays_held(tmp_path, monkeypatch):
    for i, said in enumerate(("FUSE HLDR CART 250V 10A PCB", "FUSE HOLDER BLADE 32V 30A SMD", "FUSE CLIP CARTRIDGE 250V 15A PCB",
                              "FUSE BLOCK CART 250V 6.3A PCB", "FUSE HOLDER COVER 5X20MM", "FUSEHOLDER CAP 5X20MM",
                              "FUSE KIT 0603 FAST 10 VALUES", "FUSE ACCESSORY INSULATING BOOT")):
        it = _run(tmp_path / f"{i}c", monkeypatch, "F2,1,,,HLDR-1,Acme,", _chip(), said=said, pkg="2-SMD")
        _held_without_symbol(it)
        it = _run(tmp_path / f"{i}t", monkeypatch, "F2,1,,,HLDR-1,Acme,", _table(), said=said, pkg="2-SMD")
        _held_unbuilt(it)                              # its pads are not numbered for it either
        assert "pad numbers: the drawing numbers neither pad" not in " | ".join(map(str, (it.get("librarian") or {}).get("review") or ()))
    # the BOM line calls it a holder, the part search a fuse: unsure, held
    it = _run(tmp_path / "bom", monkeypatch, "F2,1,,,HLDR-2,Acme,Fuse holder 5x20 SMD", _chip())
    _held_without_symbol(it)
    # the package is a holder's and nothing says the fuse comes fitted in it
    it = _run(tmp_path / "pkg", monkeypatch, "F2,1,,,HLDR-3,Acme,", _chip(), pkg="2-SMD, Holder")
    _held_without_symbol(it)


@lite
def test_a_block_or_holder_with_four_pads_stays_held_even_when_called_a_fuse(tmp_path, monkeypatch):
    four = [_pad(-6.0, number="1", w=1.5), _pad(-3.0, number="2", w=1.5), _pad(3.0, number="3", w=1.5), _pad(6.0, number="4", w=1.5)]
    it = _run(tmp_path / "a", monkeypatch, "F2,1,,,BLK-4,Acme,", _table(pads=four, unresolved=[]), said="FUSE BLOCK CART 250V 6.3A PCB")
    _held_without_symbol(it)
    it = _run(tmp_path / "b", monkeypatch, "F2,1,,,FUSE-4,Acme,", _table(pads=four, unresolved=[]))     # "a fuse", 4 pads
    _held_without_symbol(it)
    unnumbered = [_pad(-6.0, w=1.5), _pad(-3.0, w=1.5), _pad(3.0, w=1.5), _pad(6.0, w=1.5)]
    it = _run(tmp_path / "c", monkeypatch, "F2,1,,,FUSE-4U,Acme,", _table(pads=unnumbered))
    assert it["status"] == "held" and not (it.get("source") or {}).get("symbol"), (it.get("source"), _tried(it))
    three = [_pad(-4.0, number="1", w=1.0), _pad(0, number="2", w=1.0), _pad(4.0, number="3", w=1.0)]
    it = _run(tmp_path / "d", monkeypatch, "F2,1,,,TF-3,Acme,", _table(pads=three, unresolved=[]), said="FUSE BRD MNT 30A")
    _held_without_symbol(it)


@lite
def test_a_clip_s_joined_pads_stay_held_even_when_called_a_fuse(tmp_path, monkeypatch):
    # one terminal on two pads: the read numbers both pads 1, or says they are one net
    same = [_pad(-3.19, number="1"), _pad(3.19, number="1")]
    it = _run(tmp_path / "a", monkeypatch, "F2,1,,,CLIP-1,Acme,", _table(pads=same, unresolved=[], same_net=[["1", "1"]]))
    assert it["status"] == "held" and not (it.get("source") or {}).get("symbol"), (it.get("source"), _tried(it))
    net = [_pad(-3.19, number="1"), _pad(3.19, number="2")]
    it = _run(tmp_path / "b", monkeypatch, "F2,1,,,CLIP-2,Acme,", _table(pads=net, unresolved=[], same_net=[["1", "2"]]))
    _held_without_symbol(it)
    legs = [_pad(-3.19, number="1", type="tht", drill=1.3, w=2.6, h=2.6), _pad(3.19, number="2", type="tht", drill=1.3, w=2.6, h=2.6)]
    it = _run(tmp_path / "c", monkeypatch, "F2,1,,,CLIP-3,Acme,", _table(pads=legs, unresolved=[]))     # through-hole legs
    assert it["status"] == "held" and not (it.get("source") or {}).get("symbol"), (it.get("source"), _tried(it))


@lite
def test_diodes_leds_polarised_capacitors_and_tvs_stay_held_under_any_designator(tmp_path, monkeypatch):
    lines = (("D3,1,,,B340A-13-F,Diodes,", "DIODE SCHOTTKY 40V 3A SMA"), ("LED2,1,,,LTST-C191KRKT,Lite-On,", "LED RED CLEAR 0603 SMD"),
             ("C7,1,,,T491X107K016AT,KEMET,", "CAP TANT 100UF 10% 16V 2917"), ("C8,1,,,EEE-FK1V101P,Panasonic,", "CAP ALUM 100UF 20% 35V SMD"),
             ("D9,1,,,SMBJ5.0A,Littelfuse,", "TVS DIODE 5VWM 9.2VC SMB"), ("D10,1,,,PESD5V0S1BA,Nexperia,", "TVS DIODE 5VWM 14VC SOD323"))
    for i, (line, said) in enumerate(lines):
        for j, ln in enumerate((line, "F" + str(i + 1) + line[line.index(","):])):       # ... and mis-designated F
            it = _run(tmp_path / f"{i}{j}", monkeypatch, ln, _chip(), said=said, pkg="2-SMD")
            src = it.get("source") or {}
            assert it["status"] == "held" and src.get("symbol") not in ("standard:Fuse", "standard:Polyfuse"), (ln, src)
            assert "generic Fuse" not in _tried(it) and "generic Polyfuse" not in _tried(it), _tried(it)
    # a fuse's words on a diode's designator
    it = _run(tmp_path / "d", monkeypatch, "D1,1,,,0451002.MRL,Littelfuse,", _chip())
    assert it["status"] == "held" and (it.get("source") or {}).get("symbol") not in ("standard:Fuse", "standard:Polyfuse")


@lite
def test_a_fuse_only_the_bom_or_only_the_read_calls_one_stays_held(tmp_path, monkeypatch):
    it = _run(tmp_path / "a", monkeypatch, "F4,1,2A,,0451002.MRL,Littelfuse,Fuse 2A fast SMD", _chip(), said=None)
    _held_without_symbol(it)                                              # no part search: the BOM's word alone
    it = _run(tmp_path / "b", monkeypatch, "X4,1,,,0451002.MRL,Littelfuse,", _chip(), said=None)
    _held_without_symbol(it)                                              # the read's word alone


@lite
def test_a_fuse_whose_read_marks_a_polarity_or_lists_pins_is_not_given_the_generic_symbol(tmp_path, monkeypatch):
    for i, ext in enumerate((_chip(polarized=True), _chip(notes=["cathode band on the left terminal"]),
                             _chip(notes=["pin 1 marked with a dot"]), _chip(description="polarized device, + on pad 1"),
                             _chip(pin_count=3), _chip(land={"pad_length": 1.96, "pad_width": 3.15, "pad_center": 2.45,
                                                              "pin1_length": 2.2, "pin1_width": 3.15}))):
        it = _run(tmp_path / str(i), monkeypatch, "F4,1,,,0451002.MRL,Littelfuse,", ext)
        src = it.get("source") or {}
        assert it["status"] == "held" and src.get("symbol") not in ("standard:Fuse", "standard:Polyfuse"), (i, src, _tried(it))
    # a read that joins the two terminals (a clip's), or gives the part a third: process() drops a same_net the pin
    # table does not bear out, so the read as given is asked
    for i, ext in enumerate((_chip(same_net=[["1", "2"]]), _chip(joined_pins=["2"]),
                             _chip(exposed_pad={"length": _dim(1.0), "width": _dim(1.0)}))):
        it = _run(tmp_path / f"j{i}", monkeypatch, "F4,1,,,0451002.MRL,Littelfuse,", ext)
        src = it.get("source") or {}
        assert it["status"] == "held" and src.get("symbol") not in ("standard:Fuse", "standard:Polyfuse"), (i, src, _tried(it))
    pins = [{"num": "1", "name": "A", "type": "passive", "side": "left", "page": 4},
            {"num": "2", "name": "K", "type": "passive", "side": "right", "page": 4}]
    it = _run(tmp_path / "pins", monkeypatch, "F4,1,,,0451002.MRL,Littelfuse,", _chip(pins=pins))
    src = it.get("source") or {}                       # the read's own symbol, with its names to confirm: as before
    assert src.get("symbol") not in ("standard:Fuse", "standard:Polyfuse") and it["status"] == "held", (src, _tried(it))


def test_the_generic_symbol_needs_exactly_two_separate_smd_pads_1_and_2():
    pad = lambda n, x, kind="smd", w=1.96: f'  (pad "{n}" {kind} rect (at {x} 0) (size {w} 3.15) (layers "F.Cu" "F.Paste" "F.Mask"))\n'
    mod = lambda *pads: '(footprint "X" (layer "F.Cu")\n' + "".join(pads) + ")\n"
    res = D.process(_chip(), "X", URL, two_pad="Fuse")
    job = {"two_pad": "Fuse"}
    ok = mod(pad("1", -2.45), pad("2", 2.45))
    assert L.two_pad_symbol(job, res, ok)[0] == "Fuse"
    assert L.two_pad_symbol({"two_pad": "Polyfuse"}, res, ok)[0] == "Polyfuse"
    peg = '  (pad "" np_thru_hole circle (at 0 0) (size 1 1) (drill 1) (layers "*.Cu" "*.Mask"))\n'
    assert L.two_pad_symbol(job, res, mod(pad("1", -2.45), pad("2", 2.45), peg))[0] == "Fuse"      # a locating peg's hole
    paste = lambda n, x: f'  (pad "{n}" smd rect (at {x} 0) (size 0.8 0.8) (layers "F.Paste"))\n'
    # a wide pad's paste windows are no copper: still two pads; a numbered one would be a pad of its own
    assert L.two_pad_symbol(job, res, mod(pad("1", -2.45), paste("", -2.9), paste("", -2.0), pad("2", 2.45)))[0] == "Fuse"
    assert L.two_pad_symbol(job, res, mod(pad("1", -2.45), paste("3", -2.9), pad("2", 2.45))) is None
    turned = lambda n, x: pad(n, x).replace(f"(at {x} 0)", f"(at {x} 0 90)")
    assert L.two_pad_symbol(job, res, mod(turned("1", -2.45), turned("2", 2.45)))[0] == "Fuse"       # turned, still apart
    assert L.two_pad_symbol(job, res, mod(turned("1", -2.45), pad("2", 2.45).replace("(at 2.45 0)", "(at 2.45 0 180)")))[0] == "Fuse"
    for bad in (mod(pad("1", -2.45)), mod(pad("1", -2.45), pad("1", 2.45)), mod(pad("1", -2.45), pad("3", 2.45)),
                mod(pad("A", -2.45), pad("K", 2.45)), mod(pad("1", -2.45), pad("2", 2.45), pad("3", 6.0)),
                mod(pad("1", -2.45), pad("2", 2.45), pad("", 6.0)),                    # a third copper pad, unnumbered
                mod(pad("1", -2.45), pad("2", 2.45), pad("MP", 6.0)),
                mod(pad("1", -2.45, "thru_hole"), pad("2", 2.45, "thru_hole")),        # a clip's or a holder's legs
                mod(pad("1", -0.5), pad("2", 0.5)),                                    # overlapping copper
                mod(pad("1", -0.98), pad("2", 0.98)),                                  # touching
                # two long pads turned a quarter: 1.96 wide as written, 3.15 wide as built, and they touch
                mod(pad("1", -1.5).replace("(at -1.5 0)", "(at -1.5 0 90)"), pad("2", 1.5).replace("(at 1.5 0)", "(at 1.5 0 90)")),
                mod(pad("1", -2.45).replace("(at -2.45 0)", "(at -2.45 0 45)"), pad("2", 2.45)),    # turned 45: not judged
                mod(pad("1", -2.45).replace(" rect ", " custom "), pad("2", 2.45)),              # a drawn pad shape
                "", "not a footprint", None):
        assert L.two_pad_symbol(job, res, bad) is None, bad
    # no word from the BOM and the part search, or a kind this rule does not know: nothing
    for j in ({}, {"two_pad": None}, {"two_pad": ""}, {"two_pad": "D"}, {"two_pad": "LED"}, {"two_pad": "C_Polarized"},
              {"two_pad": "D_TVS"}, {"two_pad": True}):
        assert L.two_pad_symbol(j, res, ok) is None, j
