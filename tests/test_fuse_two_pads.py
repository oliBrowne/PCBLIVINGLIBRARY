"""Two-pad fuses read from their datasheet: the drawing numbers neither terminal and gives no pin list, as a fuse has
no polarity. The BOM (designator F) and the part search ("FUSE") make it a fuse, never the read; then the two pads are
numbered 1 / 2 and the generic Fuse / Polyfuse symbol is used. The land's independent confirmation is still needed.
Plain functions, no pytest needed: python3 -m tests.run_all test_fuse_two_pads"""
import copy

from ecadlib import crosscheck as CC, datasheet as D, ds_route as DR, librarian as L, stdparts as SP
from tests.fixtures_lite import lite

QUIET = lambda *a, **k: None
URL = "https://www.example.com/fuse-datasheet.pdf"


def _dim(nom, mn=None, mx=None, page=2):
    return {"label": "unlabeled", "min": mn, "nom": nom, "max": mx, "unit": "mm", "page": page, "figure": "Dimensions"}


def _pad(x, number=None, label=None, **k):
    return dict({"number": number, "x": x, "y": 0, "w": 4.24, "h": 3.81, "shape": "rect", "label": label}, **k)


def _holder(pads=None, unresolved=None, notes=None, **pkg):
    """An OMNI-BLOK-like fuse and holder read: two unnumbered pads in a pad table (0154002.DRT)."""
    p = {"name": "Fuseholder_154_10.62x3.81mm", "package_type": "custom", "drawing": "154 Series",
         "unresolved": ["pad numbering (pads not numbered on the drawing)"] if unresolved is None else unresolved,
         "description": "surface mount fuse and holder, 2 A", "body_length": _dim(9.73), "body_width": _dim(5.03),
         "height_max": _dim(3.81, 3.6, 3.81),
         "pad_table": {"unit": "mm", "y_axis": "up", "view": "top", "origin": "center", "footprint_origin": "center",
                       "pads": pads if pads is not None else [_pad(-3.19, label="pad (left)"), _pad(3.19, label="pad (right)")],
                       "body": {"x1": -4.865, "y1": -2.515, "x2": 4.865, "y2": 2.515}}}
    p.update(pkg)
    return {"package": p, "pins": [], "notes": list(notes or ["The two terminals are not numbered (non-polarized fuse)."]),
            "symbol_description": "Fuse and holder, 2 A", "embedded_instructions": [],
            "pin_table": {"page": 2, "figure": "none", "rows": 0}}


def _chip_fuse():
    """A NANO2 451-like read: a two-terminal chip land, no pin list (0451002.MRL)."""
    p = {"name": "Fuse_451_6.1x2.69mm", "package_type": "chip", "drawing": "451 Series", "unresolved": [],
         "description": "very fast-acting SMD fuse, 2 A", "pin_count": 2, "body_length": _dim(6.1, 5.9, 6.3, 4),
         "body_width": _dim(2.69, 2.44, 2.94, 4), "terminal_length": _dim(1.45, page=4),
         "height_max": _dim(2.69, 2.44, 2.94, 4), "land": {"pad_length": 1.96, "pad_width": 3.15, "pad_center": 2.45}}
    return {"package": p, "pins": [], "notes": ["Terminals are not numbered in the datasheet."],
            "symbol_description": "SMD fuse, 2 A", "embedded_instructions": [],
            "pin_table": {"page": 4, "figure": "none", "rows": 0}}


def _numbers(spec):
    return [q.get("number") for q in (spec.get("pad_table") or {}).get("pads") or ()]


# --- datasheet.number_unpolarised_pads --------------------------------------------------------------------------

def test_a_fuse_s_two_unnumbered_pads_are_numbered_1_2_from_the_left():
    res = D.process(_holder(pads=[_pad(3.19), _pad(-3.19)]), "0154002.DRT", URL, kind="F")
    assert _numbers(res["spec"]) == ["2", "1"], _numbers(res["spec"])
    assert not any("numbering" in str(u) for u in res["spec"].get("unresolved") or ())
    assert not any("pad numbering" in h for h in DR.hold_reasons(res)), DR.hold_reasons(res)
    assert any(r.startswith("pad numbers: ") for r in res["needs_review"])


def test_other_unresolved_entries_stay():
    res = D.process(_holder(unresolved=["pad numbering (not drawn)", "terminal_width (not drawn)"]), "F", URL, kind="F")
    assert _numbers(res["spec"]) == ["1", "2"]
    assert res["spec"]["unresolved"] == ["terminal_width (not drawn)"]


def test_the_read_alone_never_makes_a_part_a_fuse():
    # same read, no kind from the BOM / part search: held as before ("pad numbering" unresolved)
    res = D.process(_holder(), "0154002.DRT", URL)
    assert _numbers(res["spec"]) == [None, None]
    assert any("pad numbering" in h for h in DR.hold_reasons(res)), DR.hold_reasons(res)


def test_a_read_that_marks_a_polarity_is_not_numbered():
    for ext in (_holder(notes=["Pad on the left is the cathode (band)."]),
                _holder(notes=["Polarized part: + terminal on the right."]),
                _holder(pads=[_pad(-3.19, label="+"), _pad(3.19, label="-")]),
                _holder(pads=[_pad(-3.19, label="A"), _pad(3.19, label="K")]),
                _holder(notes=["pin 1 is marked by a notch"]),
                _holder(polarized=True)):
        spec = D.process(ext, "X", URL, kind="F")["spec"]
        assert _numbers(spec) == [None, None], (ext["notes"], _numbers(spec))
        assert any("numbering" in str(u) for u in spec.get("unresolved") or ())


def test_only_two_unnumbered_copper_pads_are_numbered():
    three = [_pad(-3.19), _pad(0), _pad(3.19)]
    assert _numbers(D.process(_holder(pads=three), "X", URL, kind="F")["spec"]) == [None, None, None]
    half = [_pad(-3.19, number="1"), _pad(3.19)]
    assert _numbers(D.process(_holder(pads=half), "X", URL, kind="F")["spec"]) == ["1", None]
    mount = [_pad(-3.19), _pad(3.19, role="mounting")]
    assert _numbers(D.process(_holder(pads=mount), "X", URL, kind="F")["spec"]) == [None, None]


def test_a_polarised_kind_is_never_numbered():
    for kind in ("D", "LED", "CP", "C", None, ""):
        assert _numbers(D.process(_holder(), "X", URL, kind=kind)["spec"]) == [None, None], kind


# --- stdparts.fuse_kind: the BOM and the part search, never the read ----------------------------------------------

def test_fuse_kind_takes_the_designator_and_the_words_together():
    assert SP.fuse_kind("F4", "FUSE BRD MNT 2A 125VAC/VDC 2SMD") == "F"
    assert SP.fuse_kind("F1, F2", "PTC RESET FUSE 6V 500MA") == "F"
    assert SP.fuse_kind("F1", "PolySwitch resettable") == "F"
    assert SP.fuse_kind("D1", "FUSE") is None                 # a fuse's words on a diode's designator
    assert SP.fuse_kind("F1", "DIODE SCHOTTKY 40V") is None   # a fuse's designator on a diode
    assert SP.fuse_kind("F1, D2", "FUSE") is None
    assert SP.fuse_kind("F1", "eFuse load switch IC 5V") is None
    assert SP.fuse_kind("F1", "") is None


# --- librarian.put_datasheet: the generic Fuse symbol -----------------------------------------------------------

class _Reader:
    cfg, estimate_only, model, offline, key, assistant = {}, False, "m", False, "k", None


LAND_TEXT = {"mode": "auto", "status": "agreed", "checks": [
    {"source": "pdf land text", "against": "the land drawing's printed numbers (PDF page 4)", "status": "agreed",
     "compared": ["land"], "agreed": ["pad length 1.96", "gap 2.95", "pad width 3.15"], "disagreed": [],
     "not_compared": []}]}


def _fake_src(ext, cc=LAND_TEXT):
    def src(self, st, item, ln, row, kind, mpn, fp_name, sym_name):
        self.reader = _Reader()
        said = SP.fuse_kind(ln.get("designator"), " ".join(str(x or "") for x in (item.get("description"),
                                                                                   ln.get("description"))))
        res = D.process(copy.deepcopy(ext), mpn, URL, kind=said)
        res["sidecar"]["pdf"] = {"url": URL, "where": "BOM"}
        if cc:
            res["cross_check"] = copy.deepcopy(cc)
        job = {"url": URL, "where": "BOM", "part": mpn, "name": item["name"], "data": b"%PDF-1.4", "kind": said,
               "search_description": ln.get("description") or ""}
        self.put_datasheet(st, res, job, fp_name, sym_name)
    return src


def _run(tmp_path, monkeypatch, line, ext, cc=LAND_TEXT):
    monkeypatch.setattr(L.Run, "src_datasheet", _fake_src(ext, cc))
    (tmp_path / "bom.csv").write_text("Designator,Qty,Value,Footprint,MPN,Manufacturer,Description\n" + line + "\n",
                                      encoding="utf-8")
    items = L.run(tmp_path / "bom.csv", out=tmp_path / "out", sources=["datasheet"], offline=True,
                  cache=tmp_path / "cache", rules={}, log=QUIET)
    assert len(items) == 1
    return items[0]


def _tried(it):
    return " | ".join(str(t) for t in (it.get("librarian") or {}).get("tried") or ())


@lite
def test_a_fuse_read_with_no_pins_gets_the_generic_fuse_symbol_and_is_released_on_land_text(tmp_path, monkeypatch):
    it = _run(tmp_path, monkeypatch, "F4,1,2A,,0451002.MRL,Littelfuse,FUSE BRD MNT 2A 125VAC/VDC 2SMD", _chip_fuse())
    src = it.get("source") or {}
    assert src.get("symbol") == "standard:Fuse", (src, _tried(it))
    assert str(src.get("footprint")).startswith("datasheet:"), src
    assert "confirmed: footprint agrees with the land drawing's printed numbers" in _tried(it), _tried(it)
    assert it["status"] == "ready", it.get("hold_reasons")


@lite
def test_a_resettable_fuse_gets_the_polyfuse_symbol(tmp_path, monkeypatch):
    it = _run(tmp_path, monkeypatch, "F1,1,,,MF-X050,Bourns,PTC RESETTABLE FUSE 500MA", _chip_fuse())
    assert (it.get("source") or {}).get("symbol") == "standard:Polyfuse", (it.get("source"), _tried(it))


@lite
def test_a_fuse_whose_land_is_not_confirmed_stays_held(tmp_path, monkeypatch):
    it = _run(tmp_path, monkeypatch, "F4,1,2A,,0451002.MRL,Littelfuse,FUSE BRD MNT 2A 2SMD", _chip_fuse(), cc=None)
    assert (it.get("source") or {}).get("symbol") == "standard:Fuse", _tried(it)
    assert it["status"] == "held", it.get("hold_reasons")
    assert any("datasheet reader output" in str(h) for h in it.get("hold_reasons") or ()), it.get("hold_reasons")


@lite
def test_a_two_pad_diode_with_no_pin_list_stays_held(tmp_path, monkeypatch):
    it = _run(tmp_path, monkeypatch, "D3,1,,,XYZ123,Acme,DIODE SCHOTTKY 40V 2A", _chip_fuse())
    assert it["status"] == "held" and not (it.get("source") or {}).get("symbol"), (it.get("source"), _tried(it))
    assert "no symbol: the datasheet read gives no pin list" in _tried(it), _tried(it)


@lite
def test_two_pad_polarised_caps_and_leds_with_no_pin_list_stay_held(tmp_path, monkeypatch):
    for i, line in enumerate(("C7,1,,,T491X107K016AT,KEMET,CAP TANT 100UF 16V", "LED2,1,,,LTST-C191,Lite-On,LED RED SMD")):
        (tmp_path / str(i)).mkdir()
        it = _run(tmp_path / str(i), monkeypatch, line, _chip_fuse())
        assert it["status"] == "held" and not (it.get("source") or {}).get("symbol"), (line, it.get("source"))


@lite
def test_a_fuse_holder_with_more_pads_stays_held(tmp_path, monkeypatch):
    four = [_pad(-3.19, number="1"), _pad(3.19, number="2"), _pad(-6.0, number="3", w=1.0), _pad(6.0, number="4", w=1.0)]
    it = _run(tmp_path, monkeypatch, "F2,1,,,HLDR-4,Acme,FUSE HOLDER 5X20", _holder(pads=four, unresolved=[]))
    assert it["status"] == "held" and not (it.get("source") or {}).get("symbol"), (it.get("source"), _tried(it))
    assert "no symbol" in _tried(it), _tried(it)


@lite
def test_a_fuse_read_with_three_unnumbered_pads_stays_held(tmp_path, monkeypatch):
    three = [_pad(-4.0, w=1.0), _pad(0, w=1.0), _pad(4.0, w=1.0)]
    it = _run(tmp_path, monkeypatch, "F2,1,,,TF-3,Acme,THERMAL FUSE 3 TERMINAL", _holder(pads=three))
    assert it["status"] == "held" and not (it.get("source") or {}).get("symbol"), (it.get("source"), _tried(it))
