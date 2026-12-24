"""KiCad's hole against the one the maker's drawing prints (2026-12-24: a 1.0 mm hole passed for a printed 3.0 mm as "up to 0.00 mm from
the maker's printed land", and a pin header's 0.8 mm for 0.9 without either number). A hole inside the printed tolerance is the maker's. A
smaller one is kept only when the drawing shows that the lead goes in, a larger one up to kicad_land_check.FAR; both numbers are said.
Plain functions: python3 -m tests.run_all test_holes_1224"""
import pathlib
import tempfile

from ecadlib import drawing_check as DC, kicad_land_check as KL, librarian as L, messages as M

HEADER = "kicad:Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical"


def dim(kind, value=None, lo=None, hi=None, axis="both", text=""):
    return {"kind": kind, "value": value, "min": lo, "max": hi, "axis": axis, "text": text or str(value)}


def land(*holes, **k):
    return {"pads_drawn": 2, "pad_shape": "plain", "unit": "mm", "for_part": "yes", "page": 1, "title": "Recommended hole pattern",
            "dims": [dim("pitch", 2.54, axis="horizontal"), *holes], **k}


def outline(*widths, **k):
    return {"pads_drawn": 2, "unit": "mm", "for_part": "yes", "page": 1, "title": "Dimensions", "view": "unclear",
            "dims": [dim("lead_pitch", 2.54, axis="horizontal"), *widths], **k}


def mod(hole, ring=None):
    w, h = hole if isinstance(hole, tuple) else (hole, hole)
    size = f"{w + .7:g} {h + .7:g}"
    drill = f"oval {w:g} {h:g}" if w != h else f"{w:g}"
    return '(footprint "PinHeader" (layer "F.Cu")' + "".join(
        f' (pad "{i + 1}" thru_hole {"oval" if w != h else "circle"} (at {i * 2.54} 0) (size {size}) (drill {drill}) (layers "*.Cu" "*.Mask"))'
        for i in range(2)) + ")"


class _Run(L.Run):
    def __init__(self, text, lands, outlines):
        self.out = pathlib.Path(tempfile.mkdtemp())
        (self.out / "land.kicad_mod").write_text(text, encoding="utf-8")
        self.drawings, self.rules, self.sources = {"status": "read", "why": "", "lands": lands, "outlines": outlines}, None, ["kicad", "datasheet"]

    def maker_drawings(self, *a):
        return self.drawings


def built(hole, holes, widths=(), of_lead="yes", src=HEADER, **k):
    """(what is said of a part whose footprint has this hole, is it held)."""
    st = {"symbol": {"source": "kicad:Connector:Conn_01x02_Pin"}, "verify": [], "review": [], "tried": [], "found": {},
          "footprint": {"source": src, "kicad_mod": "land.kicad_mod"}}
    run = _Run(mod(hole), [land(*holes, **k)], [outline(*widths, for_part=of_lead)] if widths else [])
    run.kicad_land_drawn(st, {"name": "XYZ-2", "parameters": []}, {}, {})
    assert bool(st["verify"]) == (st["land_check"]["result"] == KL.HELD)
    return st["land_check"]["why"], bool(st["verify"])


SQUARE = dim("lead_width", .5, .45, .55, text="\u25a1 0,50 \u00b10,05")


def test_a_hole_inside_the_makers_tolerance_is_his():
    for ours, hole in ((.75, dim("hole", .7, .7, .8)), (.7, dim("hole", .7, .7, .8)), (.8, dim("hole", .7, .7, .8)), (1.0, dim("hole", 1.1, .95, 1.25)),
                       (.9, dim("hole", None, .85, .95)), (1.0, dim("hole", 1.0))):
        why, held = built(ours, [hole])
        assert not held and "maker's printed land" in why and "hole" not in why, (ours, hole, why)


def test_a_smaller_hole_is_held_unless_the_lead_is_shown_to_go_in():
    for ours, printed in ((1.0, dim("hole", 1.5, 1.4, 1.6)), (1.0, dim("hole", 3.0)), (.8, dim("hole", .9, .85, .95)), (1.0, dim("hole", 1.1))):
        why, held = built(ours, [printed])
        assert held and why.startswith("footprint: KiCad's PinHeader_1x02_P2.54mm_Vertical does not fit the maker's drawing"), (ours, printed, why)
        assert f"a hole of {ours:g} mm" in why and f"{printed['value']:g} mm" in why, why
        assert M.explain(why)["code"] == "librarian.kicad_land_differs", why
    why, held = built(.8, [dim("hole", .9, .85, .95)], [SQUARE])       # (Wuerth 62000211121: 0.55 square is 0.78 over its corners)
    assert not held and "0.8 mm" in why and "0.9 mm" in why and "0.78 mm" in why and "0.00 mm" not in why, why
    for wide in (dim("lead_width", .6, .55, .65, text="\u25a1 0.6"), dim("lead_width", None, None, .6, text="0.6 MAX SQ.")):      # 0.92 and 0.85
        why, held = built(.8, [dim("hole", .9, .85, .95)], [wide])
        assert held and "over its corners" in why, (wide, why)
    assert built(.8, [dim("hole", .9, .85, .95)], [SQUARE, dim("lead_width", 1.0, text="\u25a1 1.0")])[1]        # the thickest of the drawing's leads counts
    for whose in ("no", "unclear"):                    # another part's lead, for all the page says
        assert built(.8, [dim("hole", .9, .85, .95)], [SQUARE], of_lead=whose)[1], whose
    for text in ("0.5", "b 0.50", "0.50 x 0.25", "8X 0.55 / 0.45", "0.5 THICK", "0.5 (diagonal 0.9)", "0.5 diamond cut"):       # a flat lead:
        why, held = built(.8, [dim("hole", .9, .85, .95)], [dim("lead_width", .5, .45, .55, text=text)])       # its other side may be the wider one
        assert held and "does not show that the lead goes in" in why, (text, why)
    for lead in (dim("lead_width", None, .5, None, text="\u25a1 0.5 MIN"), dim("lead_width", .5, text="\u25a1 0.5 MIN"), dim("lead_width", text="\u25a1 b"),
                 dim("lead_width", .3, text="\u25a1 0.3")):       # only a least size, only a letter, and far too thin for the maker's own hole
        why, held = built(.8, [dim("hole", .9, .85, .95)], [lead])
        assert held and "does not show that the lead goes in" in why, (lead, why)
    for text in ("0.025 SQ.", ".025 [0.64] SQ", "0.64SQ", "\u25fb 0.64"):          # 0.91 mm over the corners, in the drawing's own words
        assert not built(.95, [dim("hole", 1.1, 1.05, 1.15)], [dim("lead_width", .64, text=text)])[1], text
    round_ = dim("lead_width", .7, .65, .75, text="\u00d80.7 \u00b10.05")
    why, held = built(.8, [dim("hole", 1.0, .95, 1.05)], [round_])      # a round lead has no corners
    assert not held and "0.75 mm" in why and "corners" not in why, why


def test_a_larger_hole_takes_the_lead_but_not_any_hole():
    why, held = built(1.1, [dim("hole", .9, .85, .95)])
    assert not held and "1.1 mm" in why and "0.9 mm" in why and "0.20 mm" in why, why
    why, held = built(1.5, [dim("hole", .9, .85, .95)])
    assert held and "1.5 mm" in why and "0.9 mm" in why, why


def test_a_size_printed_without_a_tolerance_is_no_limit():
    """.136 in is 3.454 mm and printed as 3.5 beside it (Keystone 1042); .040 in as 1.02 (Adam Tech PH1-04-UA)."""
    for ours, printed in ((3.45, 3.5), (1.0, 1.02), (1.0, 1.05)):
        why, held = built(ours, [dim("hole", printed)])
        assert not held, (ours, printed, why)


def test_a_slot_has_two_sides_and_the_look_knows_round_holes():
    for printed in (.6, 1.2):                          # one of its sides is printed: nothing says that the other is wrong
        why, held = built((.6, 1.2), [dim("hole", printed)])
        assert not held and "a hole of" not in why, (printed, why)
    why, held = built((1.0, 1.6), [dim("hole", .65)])  # a peg's hole: the drawing's slots are not in the look at all
    assert not held and "a hole of" not in why, why
    assert built((.6, 1.2), [dim("hole", 1.8)])[1]     # smaller than any hole there, whichever way it lies


def test_a_hole_of_another_printed_size_is_not_mistaken():
    """Two sizes are printed, one for the leads and one for the pegs: the nearest one is compared."""
    assert not built(1.0, [dim("hole", 1.0), dim("hole", 3.0)])[1]
    why, held = built(1.2, [dim("hole", 1.0), dim("hole", 3.0)])
    assert not held and "1 mm" in why and "3 mm" not in why, why
    assert built(2.0, [dim("hole", 1.0), dim("hole", 3.0)])[1]


def test_pads_built_from_a_read_need_the_makers_hole():
    two = [dict(num=str(i + 1), c=(x, 0), s=(1.6, 1.6), hole=(.8, .8), ep=False) for i, x in enumerate((-1.27, 1.27))]
    say = lambda *holes, widths=(): KL.judge_read(DC.verdict(two, {"status": "read", "lands": [land(*holes)], "outlines": [outline(*widths)] if widths else []}))
    assert say(dim("hole", .8))[0] == KL.FITS and say(dim("hole", .75, .7, .8))[0] == KL.FITS
    for hole in (dim("hole", .9, .85, .95), dim("hole", 1.5), dim("hole", .6)):
        what, why = say(hole, widths=[SQUARE])          # (a lead that goes in does not make the read's hole the maker's)
        assert what == KL.HELD and "0.8 mm" in why, why


def test_another_difference_still_counts_beside_the_hole():
    k = dict(widths=[SQUARE])
    assert not built(.8, [dim("hole", .9, .85, .95)], [SQUARE])[1]
    text, holes = mod(.8).replace("(at 2.54 0)", "(at 3.2 0)"), [land(dim("hole", .9, .85, .95))]
    st = {"symbol": {"source": "kicad:Connector:Conn_01x02_Pin"}, "verify": [], "review": [], "tried": [], "found": {},
          "footprint": {"source": HEADER, "kicad_mod": "land.kicad_mod"}}
    _Run(text, holes, [outline(*k["widths"])]).kicad_land_drawn(st, {"name": "XYZ-2", "parameters": []}, {}, {})
    assert st["verify"] and "pitch" in st["verify"][0], st["land_check"]
