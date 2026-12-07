"""A fuse in its holder read from its datasheet (1000-part run 2026-12-06: 0154002.DRT): the land drawing shows two
pads and numbers neither, as a fuse has no polarity. Such a read was held "pad_table: no pad numbered 1". Now, for a
part that the BOM's designator (F) AND the part search's description both call a plain fuse (stdparts.fuse_part, never
the read's own word), the two pads are numbered 1 and 2.
Most of this file is what must NOT be numbered: any read without that word from the BOM and the part search; a read
that marks a polarity or a pin 1 anywhere; three or more pads; pads of two sizes, off one line, touching, drilled or
turned; pads the read joins (a clip's); a read that lists pins.
Plain functions, no pytest needed: python3 -m tests.run_all test_two_pad_numbering_1207"""
import copy
import tempfile

from ecadlib import datasheet as D, ds_route as DR, librarian as L

URL = "https://www.example.com/fuse-datasheet.pdf"
FUSE, PKG = "FUSE BRD MNT 2A 125VAC/VDC 2SMD", "2-SMD, Square End Block"          # DigiKey's words for 0451002.MRL


def _dim(nom, mn=None, mx=None, page=2):
    return {"label": "unlabeled", "min": mn, "nom": nom, "max": mx, "unit": "mm", "page": page, "figure": "Dimensions"}


def _pad(x, number=None, label=None, y=0, **k):
    return dict({"number": number, "x": x, "y": y, "w": 4.24, "h": 3.81, "shape": "rect", "label": label}, **k)


def _table(pads=None, unresolved=None, notes=None, table=None, **pkg):
    """A read like 0154002.DRT's (a fuse in its holder): two unnumbered pads in a pad table, no pin list."""
    p = {"name": "Fuseholder_154_10.62x3.81mm", "package_type": "custom", "drawing": "154 Series",
         "unresolved": ["pad numbering (pads not numbered on the drawing)"] if unresolved is None else unresolved,
         "description": "surface mount fuse and holder assembly, 2 A", "body_length": _dim(9.73), "body_width": _dim(5.03),
         "height_max": _dim(3.81, 3.6, 3.81),
         "pad_table": dict({"unit": "mm", "y_axis": "up", "view": "top", "origin": "center", "footprint_origin": "center",
                            "pads": pads if pads is not None else [_pad(-3.19, label="4.24 x 3.81 pad (left)"),
                                                                   _pad(3.19, label="4.24 x 3.81 pad (right)")],
                            "body": {"x1": -4.865, "y1": -2.515, "x2": 4.865, "y2": 2.515}}, **(table or {}))}
    p.update(pkg)
    return {"package": p, "pins": [], "symbol_description": "Fuse and holder assembly, 2 A Slo-Blo, SMD",
            "notes": list(notes if notes is not None else [
                "Pad centres +/-3.19 derived as (10.62-4.24)/2 (2.13 REF would give 3.185).",
                "The two terminals are not numbered anywhere in the document, so pad numbers and pins are left empty "
                "(non-polarized fuse; numbering them 1/2 would be a convention, not a datasheet value)."]),
            "embedded_instructions": [], "pin_table": {"page": 2, "figure": "none: no pin table; terminals not numbered",
                                                       "rows": 0}}


def _chip(notes=None, pins=None, **pkg):
    """A read like 0451002.MRL's: a two-terminal chip with the maker's land, no pin list."""
    p = {"name": "Fuse_451_6.1x2.69mm", "package_type": "chip", "drawing": "451 Series", "unresolved": [],
         "description": "very fast-acting SMD fuse, 2 A", "pin_count": 2, "body_length": _dim(6.1, 5.9, 6.3, 4),
         "body_width": _dim(2.69, 2.44, 2.94, 4), "terminal_length": _dim(1.45, page=4),
         "height_max": _dim(2.69, 2.44, 2.94, 4), "land": {"pad_length": 1.96, "pad_width": 3.15, "pad_center": 2.45}}
    p.update(pkg)
    return {"package": p, "pins": list(pins or []), "symbol_description": "SMD fuse, 2 A, 125 V",
            "notes": list(notes if notes is not None else [
                "Recommended pad layout (page 4): pad 1.96 (along the length) x 3.15, gap 2.95, overall 6.86. pad_center "
                "2.45 derived as (6.86-1.96)/2.", "height_max taken from the end-view 2.69 ± .25 dimension.",
                "Terminals are not numbered in the datasheet, so the pin list is empty."]),
            "embedded_instructions": [], "pin_table": {"page": 4, "figure": "none: no pin table", "rows": 0 if not pins else len(pins)}}


def _numbers(spec):
    return [q.get("number") for q in (spec.get("pad_table") or {}).get("pads") or ()]


# ================================================================= librarian.two_pad_said: what the BOM line and the part search call the part

def test_the_librarian_asks_the_bom_line_and_the_part_search_of_this_part_number():
    ln = {"designator": "F4", "description": "", "value": "2A"}
    row = {"src_description": FUSE, "src_package": PKG, "notes": "digikey: found"}
    assert L.two_pad_said({"description": FUSE}, ln, row, "0451002.MRL") == "Fuse"
    assert L.two_pad_said({}, ln, dict(row, src_description="PTC RESET FUSE 6V 500MA 1206"), "1206L050YR") == "Polyfuse"
    assert L.two_pad_said({}, ln, row, "") is None and L.two_pad_said({}, ln, row, None) is None   # no part number
    # the part search answered for another part number: its words are not this part's
    assert L.two_pad_said({}, ln, dict(row, notes="MPN mismatch: BOM 0451002.MRL vs digikey 0451002.NRL"), "0451002.MRL") is None
    assert L.two_pad_said({}, ln, {}, "0451002.MRL") is None and L.two_pad_said(None, None, None, "0451002.MRL") is None
    assert L.two_pad_said({"description": "fuse holder"}, ln, row, "0451002.MRL") is None
    assert L.two_pad_said({}, dict(ln, designator="D4"), row, "0451002.MRL") is None


# ================================================================= datasheet: the read marks no polarity, and its two
# unnumbered pads are numbered

def test_a_fuse_s_two_unnumbered_pads_are_numbered_1_and_2_from_the_left():
    res = D.process(_table(pads=[_pad(3.19), _pad(-3.19)]), "0154002.DRT", URL, two_pad="Fuse")
    assert _numbers(res["spec"]) == ["2", "1"], _numbers(res["spec"])
    assert not res["spec"].get("unresolved"), res["spec"].get("unresolved")
    assert not DR.hold_reasons(res), DR.hold_reasons(res)
    assert [r for r in res["needs_review"] if r.startswith("pad numbers: ")], res["needs_review"]
    assert not any("no pad numbered 1" in r or "build failed" in r for r in res["needs_review"]), res["needs_review"]
    # the read as given is kept as given (the sidecar shows what the model said)
    assert [q.get("number") for q in res["sidecar"]["extraction"]["package"]["pad_table"]["pads"]] == [None, None]
    # one above the other: the same either way, numbered from the first by position
    col = D.process(_table(pads=[_pad(0, y=-3.19, w=3.81, h=4.24), _pad(0, y=3.19, w=3.81, h=4.24)]), "X", URL, two_pad="Fuse")
    assert sorted(_numbers(col["spec"])) == ["1", "2"], _numbers(col["spec"])


def test_the_real_read_s_words_mark_no_polarity():
    for ext in (_table(), _chip()):
        res = D.process(ext, "X", URL, two_pad="Fuse")
        assert D.polarity_marks(res["spec"], res["sidecar"]["extraction"]) == [], \
            D.polarity_marks(res["spec"], res["sidecar"]["extraction"])
    ptc = _chip(description="PPTC resettable fuse, polymeric positive temperature coefficient device, 0.5 A hold")
    res = D.process(ptc, "X", URL, two_pad="Polyfuse")
    assert D.polarity_marks(res["spec"], res["sidecar"]["extraction"]) == []


def test_only_a_numbering_note_is_taken_off_the_unresolved_list():
    res = D.process(_table(unresolved=["pad numbering (not drawn)", "terminal_width (not drawn)"]), "X", URL, two_pad="Fuse")
    assert _numbers(res["spec"]) == ["1", "2"] and res["spec"]["unresolved"] == ["terminal_width (not drawn)"]
    # a note that says more than "not numbered" stays, and holds as it did (review 2026-12-06: a note with a second
    # unknown must never be swallowed)
    for u in ("pad numbering and pad width (neither printed)", "pad numbering (pad 2 position guessed)",
              "pad 1 location (no pin 1 mark found)", "pad numbering; the land may be another series'",
              "pad size and numbering not printed", "pad numbers (only the gap 2.13 REF is dimensioned)"):
        res = D.process(_table(unresolved=[u]), "X", URL, two_pad="Fuse")
        assert u in (res["spec"].get("unresolved") or []), (u, res["spec"].get("unresolved"))
        assert DR.hold_reasons(res), u


def test_the_read_alone_never_makes_a_part_a_fuse():
    for kind in (None, "", False):
        res = D.process(_table(), "0154002.DRT", URL, two_pad=kind)       # the read says "fuse" all over
        assert _numbers(res["spec"]) == [None, None]
        assert any("pad numbering" in h for h in DR.hold_reasons(res)), DR.hold_reasons(res)
    res = D.process(_table(), "0154002.DRT", URL)
    assert _numbers(res["spec"]) == [None, None] and DR.hold_reasons(res)


def test_a_read_that_marks_a_polarity_or_a_pin_1_is_not_numbered():
    for ext in (_table(notes=["Pad on the left is the cathode (band)."]),
                _table(notes=["Polarized part: + terminal on the right."]),
                _table(notes=["polarity: see marking"]),
                _table(notes=["anode on the left pad"]),
                _table(notes=["the positive terminal is the longer pad"]),
                _table(notes=["pin 1 is marked by a dot on the body"]),
                _table(notes=["a notch marks one end"]),
                _table(notes=["chamfered corner at terminal 1"]),
                _table(pads=[_pad(-3.19, label="+"), _pad(3.19, label="-")]),
                _table(pads=[_pad(-3.19, label="pad (+)"), _pad(3.19, label="pad (−)")]),
                _table(pads=[_pad(-3.19, label="A"), _pad(3.19, label="K")]),
                _table(pads=[_pad(-3.19, label="anode"), _pad(3.19, label="cathode")]),
                _table(unresolved=["pad numbering (not drawn)", "which pad is the cathode"]),
                _table(description="LED, red, cathode mark on the left"),
                _table(polarized=True), _table(pin1_side="left"), _table(mount="smd", pin1_side="right")):
        res = D.process(ext, "X", URL, two_pad="Fuse")
        assert _numbers(res["spec"]) == [None, None], (ext["notes"], ext["package"]["pad_table"]["pads"])
        assert D.polarity_marks(res["spec"], res["sidecar"]["extraction"]), ext["notes"]
        assert DR.hold_reasons(res) or any("no pad numbered 1" in r for r in res["needs_review"])


def test_only_two_equal_separate_unnumbered_smd_pads_are_numbered():
    P = lambda pads, **k: _numbers(D.process(_table(pads=pads, **k), "X", URL, two_pad="Fuse")["spec"])
    assert P([_pad(-3.19), _pad(0, w=1.0), _pad(3.19)]) == [None, None, None]                 # three pads
    assert P([_pad(-6), _pad(-2), _pad(2), _pad(6)]) == [None] * 4                             # a block's four
    assert P([_pad(-3.19)]) == [None]
    assert P([_pad(-3.19, number="1"), _pad(3.19)]) == ["1", None]                             # one numbered: it means something
    assert P([_pad(-3.19, number="A"), _pad(3.19, number="K")]) == ["A", "K"]
    assert P([_pad(-3.19, number="2"), _pad(3.19, number="1")]) == ["2", "1"]                  # the drawing's own numbers stay
    assert P([_pad(-3.19), _pad(3.19, role="mount")]) == [None, None]                          # a mounting pad
    assert P([_pad(-3.19), _pad(3.19, role="shield")]) == [None, None]
    assert P([_pad(-3.19, type="npth", drill=1.0), _pad(3.19)]) == [None, None]                # a locating hole
    assert P([_pad(-3.19, type="tht", drill=1.0), _pad(3.19, type="tht", drill=1.0)]) == [None, None]   # a clip's legs
    assert P([_pad(-3.19), _pad(3.19, w=2.0)]) == [None, None]                                 # unequal pads: not symmetric
    assert P([_pad(-3.19), _pad(3.19, h=2.0)]) == [None, None]
    assert P([_pad(-3.19), _pad(3.19, y=1.0)]) == [None, None]                                 # not on one line
    assert P([_pad(-1.0), _pad(1.0)]) == [None, None]                                          # the pads overlap: one copper
    assert P([_pad(-2.12), _pad(2.12)]) == [None, None]                                        # ... or touch
    assert P([_pad(0), _pad(0)]) == [None, None]
    assert P([_pad(-3.19), _pad(3.19, rotation=45)]) == [None, None]
    assert P([_pad(-3.19, polygon=[{"x": -4, "y": -1}, {"x": -2, "y": -1}, {"x": -3, "y": 1}]), _pad(3.19)]) == [None, None]
    assert P(None, table={"arrays": [{"count": 2, "x": -1, "y": 5, "dx": 2, "w": 0.5, "h": 0.5}]}) == [None, None]
    assert P(None, table={"default_pad": {"number": "1"}}) == [None, None]
    assert P(None, same_net=[["1", "2"]]) == [None, None]                                      # the read joins them
    assert P(None, pin_count=3) == [None, None] and P(None, pin_count=4) == [None, None]
    assert P(None, exposed_pad={"length": _dim(1.0), "width": _dim(1.0)}) == [None, None]
    assert P(None, package_type="connector") == [None, None]
    listed = _table()
    listed["pins"] = [{"num": "1", "name": "A", "type": "passive", "side": "left", "page": 2},
                      {"num": "2", "name": "K", "type": "passive", "side": "right", "page": 2}]
    listed["pin_table"]["rows"] = 2
    assert _numbers(D.process(listed, "X", URL, two_pad="Fuse")["spec"]) == [None, None]      # the read lists pins
    assert P(None) == ["1", "2"]                                                               # (the plain case does)


# ================================================================= the reader passes the librarian's word to the read

def _wire(ext):
    """The read in the answer's full shape (every package field, null when not given)."""
    ext = copy.deepcopy(ext)
    props = D.output_schema()["properties"]["package"]["properties"]
    for k in props:
        ext["package"].setdefault(k, None)
    t = ext["package"].get("pad_table")
    if t:
        for k in D.SCHEMA["properties"]["pad_table"]["properties"]:
            t.setdefault(k, None)
        for q in t["pads"]:
            for k in D.SCHEMA["properties"]["pad_table"]["properties"]["default_pad"]["properties"]:
                q.setdefault(k, None)
    return ext


def test_the_reader_numbers_the_pads_only_for_a_job_the_librarian_calls_a_fuse():
    from tests import test_crosscheck as TC, test_datasheet_batch as TB
    for said, want in (("Fuse", ["1", "2"]), (None, [None, None])):
        api = TC.API(lambda k, m, b: _wire(_table()))
        with tempfile.TemporaryDirectory() as d, TB.patched(api):
            rd = TC.reader(d, {"datasheet": {"cross_check": "off"}})
            job = rd.job("TESTPART", [(TC.URL, "BOM")], None)
            if said:
                job["two_pad"] = said                      # librarian.src_datasheet sets it, like search_description
            res = rd.read_now(job)
            assert _numbers(res["spec"]) == want, (said, _numbers(res["spec"]))
