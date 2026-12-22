"""Full review 2026-11-23, group 3 (change control): edits to a released part that went unnoticed.

3.1  copper besides the pads (a text string, an arc, a track on an inner layer) and keep-outs added to a released
     footprint moved no digest or were "cosmetic": no hold, no new revision.
3.3  a footprint that has copper besides its pads crashed the fingerprint, so the part could never be released.
3.2  fields edited inside a released .SchLib (MPN, designator, description, comment) were never seen by the gate, so
     the edit was never settled and a designator / description / comment edit shipped under the released revision.

The fingerprint schema went from 7 to 8 for this. A part with no copper besides its pads keeps its eid, gid, mid and
cid, and a library released with schema 7 shows no change after the upgrade (the ledger reads the release again)."""
import contextlib, copy, io, json
from pathlib import Path

from ecadlib import altium_lib as AL, change_diff as CD, change_gate as CG, fingerprint as FP, ledger as LG, sexpr
from tests.fixtures_lite import clean_all, scratch

BASE_FP = {"name": "FP", "description": "d", "height_mm": 1.0, "fills": [], "regions": [], "arcs": [], "texts": [],
           "tracks": [(-2, -1.5, 2, -1.5, 0.12, AL.TOP_OVERLAY)],
           "pads": [{"designator": "1", "x": -1.0, "y": 0, "w": 0.8, "h": 0.9, "rot": 0.0, "shape": "rect", "paste": None},
                    {"designator": "2", "x": 1.0, "y": 0, "w": 0.8, "h": 0.9, "rot": 0.0, "shape": "rect", "paste": None},
                    {"designator": "3", "x": 4.0, "y": 0, "w": 1.8, "h": 1.8, "rot": 0.0, "shape": "round",
                     "layer": AL.MULTI, "hole": 1.0}]}
PINS = [{"num": "1", "name": "A", "type": "passive", "side": "left"}, {"num": "2", "name": "K", "type": "passive", "side": "right"},
        {"num": "3", "name": "SH", "type": "passive", "side": "right"}]
ITEM = {"name": "P", "status": "ready", "librarian": {}, "folder": "Components/Misc", "description": "LED red", "comment": "X1",
        "parameters": [{"name": "Value", "value": "RED"}, {"name": "Manufacturer Part Number", "value": "X1"}],
        "symbol": {"ref": "SY", "file": "SY.SchLib"}, "footprint": {"ref": "FP", "file": "FP.PcbLib"}}
# the same land pattern as text, for the KiCad reader
K_PADS = ('(pad "1" smd rect (at -1 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask")) '
          '(pad "2" smd rect (at 1 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask"))')
K_SYM = ('(symbol "U" (property "Reference" "U" (at 0 0 0)) (property "Value" "U" (at 0 0 0)) (symbol "U_1_1" '
         '(pin passive line (at -5.08 0 0) (length 2.54) (name "A" (effects (font (size 1.27 1.27)))) '
         '(number "1" (effects (font (size 1.27 1.27))))) '
         '(pin passive line (at 5.08 0 180) (length 2.54) (name "K" (effects (font (size 1.27 1.27)))) '
         '(number "2" (effects (font (size 1.27 1.27)))))))')


def _kmod(extra=""):
    return (f'(footprint "P" (layer "F.Cu") (attr smd) (fp_line (start -2 -1) (end 2 -1) (stroke (width 0.12) (type solid)) '
            f'(layer "F.SilkS")) {K_PADS} {extra})')


def _sym(**kw):
    s = AL.ic_symbol("SY", PINS, "LED (pin 1 = cathode)", designator="D?", footprint="FP", layout=False)
    s["params"] = [("MPN", "X1"), ("Value", "LED")]
    s.update(kw)
    return s


def _write(d, fp=None, sym=None):
    AL.write_pcblib(d / "FP.PcbLib", [fp or BASE_FP])
    AL.write_schlib(d / "SY.SchLib", [sym or _sym()])


def _edited(fn):
    f = copy.deepcopy(BASE_FP)
    fn(f)
    return f


def _fp_of(d, **kw):
    _write(d, **kw)
    return FP.of_item(ITEM, d)


def _released(**kw):
    """A one-part library, its part released (revision 1) -> (folder, plan.json)."""
    d = scratch("ecadlib-r1123-")
    _write(d, **kw)
    plan = d / "plan.json"
    plan.write_text(json.dumps([ITEM]), encoding="utf-8")
    g = CG.Guard(d, "librarian")
    g.begin([ITEM])
    g.baseline([ITEM])
    g.close()
    assert LG.Ledger(d).head("P")["revision"] == 1
    return d, plan


def _guard(plan):
    """What every publisher does first: settle what is on disk. -> (status, the plan's item after it, messages)."""
    items = json.loads(plan.read_text(encoding="utf-8"))
    said = []
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        status, _ = CG.publish_guard(plan, items, "kicad", log=said.append)
    return status, json.loads(plan.read_text(encoding="utf-8"))[0], said


# ---------------------------------------------------------------- 3.1: every copper primitive, every copper layer
ALTIUM_COPPER = {
    "track": lambda lay: lambda f: f["tracks"].append((-1, 0.8, 1, 0.8, 0.3, lay)),
    "arc": lambda lay: lambda f: f["arcs"].append((0, 0, 1.0, 0, 180, 0.3, lay)),
    "fill": lambda lay: lambda f: f["fills"].append((-0.3, 0.8, 0.3, 1.2, lay)),
    "region": lambda lay: lambda f: f["regions"].append(([(-0.3, 0.8), (0.3, 0.8), (0.3, 1.2), (-0.3, 1.2)], lay)),
    "text": lambda lay: lambda f: f["texts"].append(("ABC", -1, 0.6, 1.0, 0.2, 0.0, lay)),
}


def test_any_copper_primitive_on_any_copper_layer_of_an_altium_footprint_is_electrical_and_held():
    d = scratch("ecadlib-r1123-")
    old = _fp_of(d)
    assert old["footprint"]["copper"] == [] and "copper" not in FP.electrical(old)
    for kind, make in ALTIUM_COPPER.items():
        for lay, name in ((AL.TOP, "F.Cu"), (AL.BOTTOM, "B.Cu"), (AL.MID1, "In1.Cu")):
            new = _fp_of(d, fp=_edited(make(lay)))
            ch = CD.diff(old, new)
            what = (kind, name, [(c["class"], c["text"]) for c in ch])
            assert new["hashes"]["digest"] != old["hashes"]["digest"], what
            assert new["hashes"]["eid"] != old["hashes"]["eid"] and new["hashes"]["gid"] != old["hashes"]["gid"], what
            assert any(c["class"] == "electrical" and c["what"] == "copper" and name in c["text"] for c in ch), what
            assert CG.decide(ch, CG.POLICY)["action"] == "hold", what
            assert not any(c["what"] == "other" for c in ch), ("told once, never as a cosmetic drawing change", what)
            assert CD.diff(new, old) and CG.decide(CD.diff(new, old), CG.POLICY)["action"] == "hold", ("removed", what)


def test_copper_text_across_two_pads_names_the_text():
    d = scratch("ecadlib-r1123-")
    old = _fp_of(d)
    new = _fp_of(d, fp=_edited(lambda f: f["texts"].append(("IIIIIIII", -1, -0.2, 0.5, 0.1, 0.0, AL.TOP))))
    [c] = [c for c in CD.diff(old, new) if c["what"] == "copper"]
    assert "added: text IIIIIIII on F.Cu" in c["text"] and "can join pads" in c["text"], c


def test_a_keep_out_in_an_altium_footprint_is_held():
    d = scratch("ecadlib-r1123-")
    old = _fp_of(d)
    new = _fp_of(d, fp=_edited(lambda f: f["regions"].append(([(-1, 1), (1, 1), (1, 2), (-1, 2)], AL.KEEPOUT, 31))))
    ch = CD.diff(old, new)
    assert [(c["class"], c["what"]) for c in ch] == [("geometry-major", "keepouts")], ch
    assert CG.decide(ch, CG.POLICY)["action"] == "hold" and new["hashes"]["gid"] != old["hashes"]["gid"]


def test_what_a_keep_out_region_keeps_out_is_fingerprinted():
    """KEEPOUTRESTRICTIONS: a keep-out for every object (31) made one for vias only (1) lets tracks through."""
    d = scratch("ecadlib-r1123-")
    box = [(-1, 1), (1, 1), (1, 2), (-1, 2)]
    old = _fp_of(d, fp=_edited(lambda f: f["regions"].append((box, AL.KEEPOUT, 31))))
    new = _fp_of(d, fp=_edited(lambda f: f["regions"].append((box, AL.KEEPOUT, 1))))
    assert [len(e) for e in old["footprint"]["copper"]] == [4], old["footprint"]["copper"]   # 31: as KiCad's entry
    assert any("keeps out 1" in e for e in new["footprint"]["copper"]), new["footprint"]["copper"]
    ch = CD.diff(old, new)
    assert [(c["class"], c["what"]) for c in ch] == [("geometry-major", "keepouts")], ch
    assert CG.decide(ch, CG.POLICY)["action"] == "hold" and new["hashes"]["gid"] != old["hashes"]["gid"]


def test_a_via_and_a_keep_out_track_are_copper_entries():
    """Records the writer never makes, as altium_lib.parse_pcb_data gives them."""
    import struct
    head = lambda layer, flags=0: struct.pack("<BHHHHI", layer, flags, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFFFFFF)
    via = {"type": "via", "layer": AL.MULTI,
           "raw": [head(AL.MULTI) + struct.pack("<4iBB", AL.mm(1), AL.mm(2), AL.mm(0.6), AL.mm(0.3), 1, 32)]}
    ko = {"type": "track", "layer": AL.TOP_OVERLAY, "x1": 0, "y1": 0, "x2": AL.mm(1), "y2": 0, "w": AL.mm(0.2),
          "raw": [head(AL.TOP_OVERLAY, 0x200)]}
    silk = dict(ko, raw=[head(AL.TOP_OVERLAY)])
    got = FP._altium_copper({"records": [via, ko, silk]})
    assert [e[:3] for e in got] == [["line", f"layer {AL.TOP_OVERLAY}", True], ["via", "*.Cu", False]], got
    assert got[1][3:] == [[FP.qmm(1), FP.qmm(-2)], FP.qmm(0.6), FP.qmm(0.3), 1, 32], got
    art = FP._altium_art({"records": [via, ko, silk]})
    assert len(art["silk"]) == 1 and not art["other"], art


KICAD_COPPER = {
    "text on F.Cu": ('(fp_text user "ABC" (at 0 0.6) (layer "F.Cu") (effects (font (size 1 1) (thickness 0.2))))', "electrical"),
    "arc on F.Cu": ('(fp_arc (start -1 0.9) (mid 0 1.4) (end 1 0.9) (stroke (width 0.3) (type solid)) (layer "F.Cu"))', "electrical"),
    "line on an inner layer": ('(fp_line (start -1 0.8) (end 1 0.8) (stroke (width 0.3) (type solid)) (layer "In1.Cu"))', "electrical"),
    "polygon on B.Cu": ('(fp_poly (pts (xy -0.3 0.8) (xy 0.3 0.8) (xy 0.3 1.2)) (stroke (width 0) (type solid)) (fill solid) '
                        '(layer "B.Cu"))', "electrical"),
    "circle on F.Cu": ('(fp_circle (center 0 1.5) (end 0.3 1.5) (stroke (width 0.1) (type solid)) (fill none) (layer "F.Cu"))',
                       "electrical"),
    "copper zone": ('(zone (net 0) (net_name "") (layer "F.Cu") (hatch edge 0.5) (polygon (pts (xy -1 1) (xy 1 1) (xy 1 2))))',
                    "electrical"),
    "keep-out zone": ('(zone (net 0) (net_name "") (layer "F.Cu") (hatch edge 0.5) (keepout (tracks not_allowed) '
                      '(vias not_allowed) (pads allowed) (copperpour not_allowed) (footprints allowed)) '
                      '(polygon (pts (xy -1 1) (xy 1 1) (xy 1 2) (xy -1 2))))', "geometry-major"),
}


def test_any_copper_primitive_and_keep_out_of_a_kicad_footprint_is_held():
    old = FP.of_kicad(sexpr.parse(K_SYM), _kmod(), part="P")
    assert old["footprint"]["copper"] == []
    for label, (extra, cls) in KICAD_COPPER.items():
        new = FP.of_kicad(sexpr.parse(K_SYM), _kmod(extra), part="P")
        ch = CD.diff(old, new)
        assert new["hashes"]["gid"] != old["hashes"]["gid"], label
        assert CD.worst(ch) == cls and CG.decide(ch, CG.POLICY)["action"] == "hold", (label, ch)
        if cls == "electrical":
            assert new["hashes"]["eid"] != old["hashes"]["eid"], label


def test_a_part_with_no_copper_besides_its_pads_keeps_its_hashes():
    """eid, gid, mid and cid as the schema 7 ecadlib computed them (run on the commit before this change): only the
    schema number and the digest moved, so nothing downstream that compares these sees another part."""
    k = FP.of_kicad(sexpr.parse(K_SYM), _kmod(), part="P")
    assert {x: k["hashes"][x][:12] for x in ("eid", "gid", "mid", "cid")} == \
        {"eid": "55b2e1bf7e80", "gid": "b26fde23f181", "mid": "cd8bdd190722", "cid": "ffea2cf5e716"}, k["hashes"]
    d = scratch("ecadlib-r1123-")
    AL.write_pcblib(d / "FP.PcbLib", [BASE_FP])
    AL.write_schlib(d / "SY.SchLib", [AL.ic_symbol("SY", PINS, "d", designator="D?", footprint="FP", layout=False)])
    item = dict(ITEM, description=None, comment=None,
                parameters=[{"name": "Value", "value": "LED"}, {"name": "Manufacturer Part Number", "value": "X1"}])
    a = FP.of_item({k_: v for k_, v in item.items() if v is not None and k_ != "folder"}, d)
    assert {x: a["hashes"][x][:12] for x in ("eid", "gid", "mid", "cid")} == \
        {"eid": "e21a9f9e4236", "gid": "2088cc8623e0", "mid": "47659eded663", "cid": "dc8c1d8c6b13"}, a["hashes"]
    assert a["schema"] == FP.SCHEMA == 8


# ---------------------------------------------------------------- what else makes copper: nothing on copper is skipped
def _a_cu(*recs):
    """Record bytes -> the copper entries, as read from a .PcbLib's Data stream."""
    return FP._altium_copper({"records": AL.parse_pcb_data(AL.sblock("FP") + b"".join(recs))[1]})


def _patched(rec, at, data):
    """rec (type byte, 4-byte length, body) with the body bytes from `at` replaced."""
    b = bytearray(rec)
    b[5 + at:5 + at + len(data)] = data
    return bytes(b)


def _held_as_copper(old, new):
    a = {"footprint": {"copper": old}}
    b = {"footprint": {"copper": new}}
    out = []
    CD._copper(a["footprint"]["copper"], b["footprint"]["copper"], out)
    return bool(out) and out[0]["class"] == "electrical" and CG.decide(out, CG.POLICY)["action"] == "hold"


def test_copper_text_turned_into_a_filled_box_or_a_barcode_is_held():
    """Inverted text is a filled copper rectangle with the letters cut out, a barcode is copper bars: over two pads
    either joins them. The same string at the same place and size is not the same copper."""
    t = AL.text_rec("ABC", AL.mm(-1), AL.mm(-0.2), AL.mm(0.5), AL.mm(0.1), AL.TOP)
    old = _a_cu(t)
    assert old == _a_cu(t) and len(old) == 1
    for label, at, data in (("inverted", 110, b"\x01"), ("inverted border", 111, (2000000).to_bytes(4, "little")),
                            ("barcode", 43, b"\x02"), ("TrueType", 43, b"\x01"), ("bold", 44, b"\x01"),
                            ("font name", 46, "Wingdings".encode("utf-16-le"))):
        assert _held_as_copper(old, _a_cu(_patched(t, at, data))), label


def test_a_copper_region_with_a_hole_is_not_the_region_without_it():
    """A hole keeps a region clear of a pad inside it: the hole taken away, the region covers the pad."""
    import struct
    pts = [(AL.mm(-3), AL.mm(-2)), (AL.mm(3), AL.mm(-2)), (AL.mm(3), AL.mm(2)), (AL.mm(-3), AL.mm(2))]
    r = AL.region_rec(pts, AL.TOP)
    hole = struct.pack("<I", 3) + b"".join(struct.pack("<2d", float(x), float(y)) for x, y in pts[:3])
    holed = b"\x0b" + AL.block(r[5:] + hole)
    old, new = _a_cu(holed), _a_cu(r)
    assert _held_as_copper(old, new) and _held_as_copper(new, old)
    assert _a_cu(r) == [["poly", "F.Cu", False, [FP._a_xy(x, y) for x, y in pts]]], "a plain region reads as before"
    assert _held_as_copper(new, _a_cu(_patched(r, 13, b"\x00\x01"))), "the region's own header bytes count too"


K_TEXT = '(fp_text user "ABC" (at 0 -0.2) (layer "F.Cu"%s) (effects (font (size 0.5 0.5) (thickness 0.1)%s)%s))'
KICAD_MORE_COPPER = {
    "knockout text": (K_TEXT % ("", "", ""), K_TEXT % (" knockout", "", "")),
    "bold text": (K_TEXT % ("", "", ""), K_TEXT % ("", " bold", "")),
    "mirrored text": (K_TEXT % ("", "", ""), K_TEXT % ("", "", " (justify mirror)")),
    "a text box with a border": ("", '(fp_text_box "X" (start -1 -0.5) (end 1 0.5) (layer "F.Cu") (effects (font (size 1 1))) '
                                     '(border yes) (stroke (width 0.3) (type solid)))'),
    "a wider text box border": ('(fp_text_box "X" (start -1 -0.5) (end 1 0.5) (layer "F.Cu") (effects (font (size 1 1))) '
                                '(border yes) (stroke (width 0.3) (type solid)))',
                                '(fp_text_box "X" (start -1 -0.2) (end 1 0.2) (layer "F.Cu") (effects (font (size 1 1))) '
                                '(border yes) (stroke (width 0.9) (type solid)))'),
    "a dimension": ("", '(dimension (type aligned) (layer "F.Cu") (pts (xy -1 0) (xy 1 0)) (height 1) (gr_text "2 mm" (at 0 1) '
                        '(layer "F.Cu") (effects (font (size 1 1) (thickness 0.15)))) (style (thickness 0.3)))'),
    "a table": ("", '(table (column_count 1) (layer "F.Cu") (border (external yes) (stroke (width 0.3))) (cells (table_cell "X" '
                    '(start -1 -0.5) (end 1 0.5) (layer "F.Cu"))))'),
    "a picture": ("", '(image (at 0 0) (layer "B.Cu") (data "iVBORw0KGgo="))'),
    "an item this ecadlib does not know": ("", '(fp_newthing (start -1 0) (end 1 0) (layers "In1.Cu" "In2.Cu"))'),
}


def test_anything_else_on_a_copper_layer_of_a_kicad_footprint_is_held_never_skipped():
    """A text's knock-out (a filled copper box), a text box border, and items the reader has no words for (a
    dimension, a table, a picture, a new kind of item): on a copper layer each is copper."""
    for label, (a, b) in KICAD_MORE_COPPER.items():
        old = FP.of_kicad(sexpr.parse(K_SYM), _kmod(a), part="P")
        new = FP.of_kicad(sexpr.parse(K_SYM), _kmod(b), part="P")
        ch = CD.diff(old, new)
        assert new["hashes"]["eid"] != old["hashes"]["eid"] and new["hashes"]["gid"] != old["hashes"]["gid"], label
        assert CD.worst(ch) == "electrical" and CG.decide(ch, CG.POLICY)["action"] == "hold", (label, ch)
    # the item's own id is not copper: KiCad gives a saved item a new one
    one = '(fp_text user "ABC" (at 0 0) (layer "F.Cu") (uuid "%s") (effects (font (size 1 1) (thickness 0.2))))'
    assert FP.kicad_footprint(_kmod(one % "a-1"))[0]["copper"] == FP.kicad_footprint(_kmod(one % "b-2"))[0]["copper"]
    # and what is not on copper stays out: the footprint's own (layer "F.Cu"), silk, a group
    assert FP.kicad_footprint(_kmod('(group "" (id abc) (members x y)) (image (at 0 0) (layer "F.SilkS") (data "x"))'))[0]["copper"] == []


# ---------------------------------------------------------------- 3.3: copper besides the pads no longer crashes
NETTIE = ('(footprint "NETTIE" (layer "F.Cu") (attr smd) '
          '(pad "1" smd rect (at -1 0) (size 0.8 0.9) (layers "F.Cu" "F.Mask")) '
          '(pad "2" smd rect (at 1 0) (size 0.8 0.9) (layers "F.Cu" "F.Mask")) '
          '(fp_line (start -1 0) (end 1 0) (stroke (width 0.3) (type solid)) (layer "F.Cu")))')


def test_a_footprint_with_a_copper_track_fingerprints_in_both_tools_and_can_be_released():
    kl, _, _ = FP.kicad_footprint(NETTIE)                  # was: ValueError (Invalid literal for Fraction: 'F')
    d = scratch("ecadlib-r1123-")
    fp = {"name": "NETTIE", "description": "", "height_mm": 0, "fills": [], "regions": [], "arcs": [], "texts": [],
          "tracks": [(-1, 0, 1, 0, 0.3, AL.TOP)],
          "pads": [{"designator": n, "x": x, "y": 0, "w": 0.8, "h": 0.9, "rot": 0.0, "shape": "rect", "paste": "none"}
                   for n, x in (("1", -1.0), ("2", 1.0))]}
    AL.write_pcblib(d / "NETTIE.PcbLib", [fp])
    al, _, _ = FP.altium_footprint(AL.read_pcblib(d / "NETTIE.PcbLib")[0])
    assert kl["copper"] == al["copper"] == [["line", "F.Cu", False, [[FP.qmm(-1), 0.0], [FP.qmm(1), 0.0]], FP.qmm(0.3)]]
    AL.write_schlib(d / "NT.SchLib", [AL.ic_symbol("NT", PINS[:2], footprint="NETTIE", layout=False)])
    item = {"name": "NT1", "status": "ready", "parameters": [{"name": "Value", "value": "NetTie"}],
            "symbol": {"ref": "NT", "file": "NT.SchLib"}, "footprint": {"ref": "NETTIE", "file": "NETTIE.PcbLib"}}
    got = FP.of_item(item, d)
    assert not got.get("notes") and got["footprint"] is not None, got.get("notes")
    g = CG.Guard(d, "librarian")
    g.begin([item])
    g.baseline([item])
    g.close()
    assert LG.Ledger(d).head("NT1")["revision"] == 1, "the part is released (it was stuck: footprint unreadable)"


# ---------------------------------------------------------------- 3.1 through the gate
def test_copper_text_added_to_a_released_pcblib_is_held_and_the_released_file_goes_out():
    d, plan = _released()
    f = d / "FP.PcbLib"
    before = f.read_bytes()
    AL.write_pcblib(f, [_edited(lambda x: x["texts"].append(("IIIIIIII", -1, -0.2, 0.5, 0.1, 0.0, AL.TOP)))])
    assert f.read_bytes() != before
    status, it, said = _guard(plan)
    assert it["change"]["state"] == "held" and "text IIIIIIII on F.Cu" in it["change"]["summary"], it.get("change")
    assert f.read_bytes() == before, "the released .PcbLib is back, byte for byte"
    lg = LG.Ledger(d)
    assert lg.head("P")["revision"] == 1 and lg.proposal("P")["classes"].get("electrical")
    assert CG.released_bytes(lg, it, f, d) == (before, None)


# ---------------------------------------------------------------- the upgrade: schema 7 -> 8
def _age_to_7(d):
    """Every stored fingerprint as the schema 7 ecadlib wrote it: no symbol "file", "copper" always empty, inner
    copper and keep-outs under "other" drawing, copper text and arcs not recorded at all."""
    lg = LG.Ledger(d)
    out = []
    for line in lg.path.read_text(encoding="utf-8").splitlines():
        e = json.loads(line)
        if e.get("fingerprint"):
            fp = lg.get_json(e["fingerprint"])
            fp["schema"] = 7
            (fp.get("symbol") or {}).pop("file", None)
            foot = fp.get("footprint")
            if foot:
                foot["art"]["other"] = sorted(foot["art"]["other"] + [["region", AL.KEEPOUT, c[3]] for c in foot["copper"]
                                                                      if c[1] == "keepout"], key=json.dumps)
                foot["copper"] = []
            fp["hashes"] = FP.hashes(fp)
            e["fingerprint"], e["digest"] = lg.put_json(fp), fp["hashes"]["digest"]
            e.update({k: fp["hashes"][k] for k in ("eid", "gid", "mid", "cid")})
        out.append(json.dumps(e, sort_keys=True, ensure_ascii=False))
    lg.path.write_text("\n".join(out) + "\n", encoding="utf-8")
    __import__("shutil").rmtree(lg.store / "marks", ignore_errors=True)


def _released_with(fp):
    d = scratch("ecadlib-r1123-")
    _write(d, fp=fp)
    plan = d / "plan.json"
    plan.write_text(json.dumps([ITEM]), encoding="utf-8")
    g = CG.Guard(d, "librarian")
    g.begin([ITEM])
    g.baseline([ITEM])
    g.close()
    return d, plan


def test_a_library_released_with_schema_7_shows_no_change_and_later_edits_are_held():
    """Parts released by the previous ecadlib, one of them with a keep-out, copper text and an inner track already in
    its footprint: nothing looks edited after the upgrade (the release is read again from its snapshot), no ledger line
    is added; copper added afterwards, and copper taken away, is held."""
    had = _edited(lambda f: (f["regions"].append(([(-1, 1), (1, 1), (1, 2), (-1, 2)], AL.KEEPOUT, 31)),
                             f["texts"].append(("REV A", 3, 1.5, 0.5, 0.1, 0.0, AL.TOP)),
                             f["tracks"].append((3, 2.5, 5, 2.5, 0.2, AL.MID1))))
    for fp0 in (BASE_FP, had):
        d, plan = _released_with(fp0)
        _age_to_7(d)
        lg = LG.Ledger(d)
        assert lg.get_json(lg.head("P")["fingerprint"])["schema"] == 7
        assert FP.of_item(ITEM, d)["hashes"]["digest"] != lg.head("P")["digest"]      # another schema, another digest
        n = len(lg.lines())
        status, it, said = _guard(plan)
        assert "change" not in it and status["P"] is None and len(LG.Ledger(d).lines()) == n, (it.get("change"), said)
        f = d / "FP.PcbLib"
        before = f.read_bytes()
        more = copy.deepcopy(fp0)
        more["arcs"].append((0, 0, 1.0, 0, 180, 0.3, AL.TOP))
        AL.write_pcblib(f, [more])
        status, it, said = _guard(plan)
        assert it["change"]["state"] == "held" and "arc on F.Cu" in it["change"]["summary"], it.get("change")
        assert f.read_bytes() == before
    less = copy.deepcopy(had)                                  # the copper text the release had, deleted by hand
    less["texts"] = [t for t in less["texts"] if t[0] != "REV A"]
    AL.write_pcblib(f, [less])
    status, it, said = _guard(plan)
    assert it["change"]["state"] == "held" and "removed: text REV A on F.Cu" in json.dumps(it["change"]), it["change"]


# ---------------------------------------------------------------- 3.2: fields inside a released .SchLib
# Another part number or maker written into the symbol: held, the released file is put back.
SCHLIB_HELD = {
    "MPN": (dict(params=[("MPN", "X2"), ("Value", "LED")]), "parameter MPN inside the symbol SY changed from X1 to X2"),
    "a second MPN added": (dict(params=[("MPN", "X1"), ("Value", "LED"), ("Manufacturer Part Number", "OTHER")]),
                           "parameter Manufacturer Part Number inside the symbol SY added (OTHER)"),
    "manufacturer": (dict(params=[("MPN", "X1"), ("Value", "LED"), ("Manufacturer", "ACME")]),
                     "parameter Manufacturer inside the symbol SY added (ACME)"),
}
# What the symbol's source says about itself (KiCad's "Resistor, US symbol", Value "R_US", Reference "R"): ecadlib's
# own writers change these on a re-run (another symbol style, another source symbol, a category's designator), so
# they are not the part's identity. A change is cosmetic: it passes and is a new revision, never revision 1 again.
SCHLIB_PASSED = {
    "value": (dict(params=[("MPN", "X1"), ("Value", "10k")]), "parameter Value inside the symbol SY changed from LED to 10k"),
    "designator": (dict(designator="U?"), "the designator inside the symbol SY changed from D? to U?"),
    "description": (dict(description="LED (pin 1 = anode)"), "the description inside the symbol SY changed"),
    "comment": (dict(comment="=Value2"), "the comment inside the symbol SY changed from * to =Value2"),
    "a note": (dict(params=[("MPN", "X1"), ("Value", "LED"), ("Note", "checked")]),
               "parameter Note inside the symbol SY added (checked)"),
}


def test_a_field_edited_inside_a_released_schlib_is_held_and_then_settled():
    for label, (edit, want) in SCHLIB_HELD.items():
        d, plan = _released()
        f = d / "SY.SchLib"
        before = f.read_bytes()
        AL.write_schlib(f, [_sym(**edit)])
        assert f.read_bytes() != before, label
        fp = FP.of_item(ITEM, d)
        assert fp["hashes"]["digest"] != LG.Ledger(d).head("P")["digest"], (label, "the gate sees the edit")
        assert fp["hashes"]["eid"] == LG.Ledger(d).head("P")["eid"], (label, "the plan's identity is not the file's")
        status, it, said = _guard(plan)
        assert it["change"]["state"] == "held" and want in json.dumps(it["change"]), (label, it.get("change"))
        assert "identity" in LG.Ledger(d).proposal("P")["classes"], label
        assert f.read_bytes() == before, (label, "the released .SchLib is back, byte for byte")
        lg = LG.Ledger(d)
        assert lg.head("P")["revision"] == 1
        # settled: the next run has nothing left to say about the file, and a publisher ships it as it is
        assert CG.released_bytes(lg, it, f, d) == (before, None), label
        n = len(lg.lines())
        _guard(plan)
        assert [e["event"] for e in LG.Ledger(d).lines()[n:]] == [], label


def test_a_description_designator_comment_or_value_edited_inside_a_released_schlib_is_a_new_revision():
    yard = [(-5, -2, 5, -2), (5, -2, 5, 2), (5, 2, -5, 2), (-5, 2, -5, -2)]       # a land that passes the release check
    land = _edited(lambda f: f["tracks"].extend((*seg, 0.05, AL.MECH15) for seg in yard))
    for label, (edit, want) in SCHLIB_PASSED.items():
        d, plan = _released(fp=land)
        f = d / "SY.SchLib"
        AL.write_schlib(f, [_sym(**edit)])
        edited = f.read_bytes()
        ch = CD.diff(_fp_of(scratch("ecadlib-r1123-"), fp=land), FP.of_item(ITEM, d))   # (the release: what _released wrote)
        assert [c["class"] for c in ch] == ["cosmetic"] and want in ch[0]["text"], (label, ch)
        assert "edited in the library file" not in ch[0]["text"], (label, "ecadlib's own writers change these too")
        status, it, said = _guard(plan)
        lg = LG.Ledger(d)
        assert lg.head("P")["revision"] == 2, (label, it.get("change"), said, "not shipped as revision 1")
        assert (it.get("change") or {}).get("state") != "held" and lg.proposal("P") is None, (label, it.get("change"))
        assert f.read_bytes() == edited, label
        assert CG.released_bytes(lg, it, f, d) == (edited, None), label
        n = len(lg.lines())                    # settled: the next run has nothing left to say
        _guard(plan)
        assert [e["event"] for e in LG.Ledger(d).lines()[n:]] == [], label


def test_the_altium_and_kicad_readers_agree_that_a_reworded_description_is_cosmetic():
    """KiCad's library rewords a symbol's description: the same edit read from a .kicad_sym (a property) and from
    the .SchLib made of it must get the same class, and must pass."""
    d = scratch("ecadlib-r1123-")
    def k(desc):
        text = K_SYM.replace('(symbol "U_1_1"', f'(property "Description" "{desc}" (at 0 0 0)) (symbol "U_1_1"')
        sym, props = FP.kicad_symbol([sexpr.parse(text)])
        return FP.build("P", symbol=sym, params=dict(FP.item_params(ITEM), **props))
    kc = CD.diff(k("Resistor"), k("Resistor, small"))
    ac = CD.diff(_fp_of(d, sym=_sym(description="Resistor")), _fp_of(d, sym=_sym(description="Resistor, small")))
    for ch in (kc, ac):
        assert ch and {c["class"] for c in ch} == {"cosmetic"} and CG.decide(ch, CG.POLICY)["action"] == "pass", ch


def test_real_pin_changes_are_told_before_the_symbol_files_own_text():
    """A refresh that swaps the source symbol changes its description and Value too: the pin changes lead the line."""
    d = scratch("ecadlib-r1123-")
    old = _fp_of(d)
    pins = [dict(PINS[0], type="power"), dict(PINS[1], type="output"), dict(PINS[2], name="GND")]
    other = AL.ic_symbol("SY", pins, "LED, another drawing", designator="LED?", footprint="FP", layout=False)
    other["params"] = [("MPN", "X1"), ("Value", "LED_Small")]
    ch = CD.diff(old, _fp_of(d, sym=other))
    file_at = [i for i, c in enumerate(ch) if c["what"].startswith("file ")]
    pin_at = [i for i, c in enumerate(ch) if c["what"].startswith("pin ") and c["class"] == "electrical"]
    assert len(pin_at) >= 3 and len(file_at) == 3 and max(pin_at) < min(file_at), ch
    assert file_at == list(range(len(ch) - 3, len(ch))), ("the file's own text comes last", ch)
    assert all("inside the symbol" not in t for t in CD.summary(ch).split(" (+")[0].split("; ")), CD.summary(ch)


def test_switching_the_resistor_style_and_refreshing_is_a_new_revision_not_a_hold():
    """[symbols] resistor = "iec" and librarian --refresh on a released library: ecadlib redraws the shared Resistor
    from another source symbol (its description and Value differ). Nobody edited a file: both resistors pass."""
    import os, subprocess, sys
    repo = Path(__file__).resolve().parents[1]
    d = scratch("ecadlib-r1123-")
    (d / "bom.csv").write_text(
        "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,LCSC Part Number,Description,Datasheet\n"
        "R1,1,10k,R_0402_1005Metric,Yageo,RC0402FR-0710KL,,Resistor 10k 0402,https://example.com/r.pdf\n"
        "R2,1,1k,R_0603_1608Metric,Yageo,RC0603FR-071KL,,Resistor 1k 0603,https://example.com/r2.pdf\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "ECADLIB_")) and k != "NEXAR_TOKEN"}
    env.update(ECADLIB_HOME=str(d / "home"), NO_COLOR="1", ECADLIB_USER="Tester <tester@example.com>",
               PYTHONPATH=os.pathsep.join([str(repo), env.get("PYTHONPATH", "")]))
    run = lambda *more: subprocess.run([sys.executable, "-m", "ecadlib", "librarian", "bom.csv", "-o", "lib", "--offline",
                                        "--sources", "standard", *more], cwd=d, env=env, capture_output=True, text=True, timeout=300)
    r = run()
    assert r.returncode == 0, r.stdout + r.stderr
    parts = ("RES-0402-10k", "RES-0603-1k")
    assert [LG.Ledger(d / "lib").head(p)["revision"] for p in parts] == [1, 1]
    (d / "ecadlib.toml").write_text('[symbols]\nresistor = "iec"\n', encoding="utf-8")
    r = run("--refresh")
    assert r.returncode == 0 and "change hold" not in r.stdout + r.stderr and " held" not in r.stdout, r.stdout + r.stderr
    lg = LG.Ledger(d / "lib")
    assert [e["event"] for e in lg.lines()].count("hold") == 0, r.stdout
    assert [lg.head(p)["revision"] for p in parts] == [2, 2], r.stdout
    items = json.loads((d / "lib/plan.json").read_text(encoding="utf-8"))
    assert all((i.get("change") or {}).get("state") != "held" and i["status"] == "ready" for i in items), items


def test_a_symbol_fingerprint_without_file_fields_is_compared_on_what_it_recorded():
    """A fingerprint stored before schema 8 whose files cannot be read again has no "file": nothing is reported for it."""
    d = scratch("ecadlib-r1123-")
    new = _fp_of(d)
    old = copy.deepcopy(new)
    old["schema"] = 7
    old["symbol"].pop("file")
    old["hashes"] = FP.hashes(old)
    assert CD.diff_stored(old, new) == []


clean_all(globals())
