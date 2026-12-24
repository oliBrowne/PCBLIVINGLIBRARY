"""Parts that got no footprint though their datasheet prints what was missing (2026-12-24). Each rule has the wrong parts it
could have released beside the right one it was made for: those stay held.
Plain functions: python3 -m tests.run_all test_read_gaps_1224"""
import copy

from ecadlib import datasheet as D, drawing_check as DC, kicad_land_check as KL, sheet_says as S

H, V = "horizontal", "vertical"


def dim(kind, axis, value=None, lo=None, hi=None):
    return {"kind": kind, "axis": axis, "value": value, "min": lo, "max": hi}


def pad(x, y, w, h, hole=0.0, num="", ep=False):
    return {"num": num, "c": (x, y), "s": (w, h), "hole": (hole, hole), "ep": ep}


def land_of(gap, long_, wide, **kw):
    c = (gap + long_) / 2
    return [pad(-c, 0, long_, wide, **kw), pad(c, 0, long_, wide, **kw)]


# ------------------------------------------------------------------ the two numbers of an SMD can's name (EEE-FK1C221P)
def can(name="CP_Elec_8x6.2mm", base=8.3, long_=8.3, height=6.2):
    return {"name": name, "package_type": "chip", "pin_count": 2, "body_width": {"nom": base}, "body_length": {"nom": long_},
            "height_max": height}


def body_said(spec):
    review = []
    D.self_check(spec, {"pins": [{"num": "1"}, {"num": "2"}]}, review)
    return any("name says body" in str(r) for r in review)


def test_a_cans_name_is_its_diameter_and_height():
    assert not body_said(can()) and not body_said(can("CP_Elec_8x10.2mm", height=10.2))
    assert not body_said(can(long_=9.0))                               # over the terminals


def test_a_cans_name_that_is_not_its_drawing_is_still_said():
    assert body_said(can(base=6.6, long_=6.6))                         # the 6.3 mm can's row
    assert body_said(can(base=10.3, long_=10.3))                       # the 10 mm can's
    assert body_said(can(height=10.2)) and body_said(can(height=None))
    assert body_said(can("L_8x6.2mm")) and body_said(can("CP_Elec_6.2x8mm"))


# ------------------------------------------------------------------ a pad the maker prints wider than its lead (SRP7030)
COIL = {"status": "read", "why": "", "lands": [
    {"page": 1, "title": "Recommended Layout", "for_part": "yes", "pads_drawn": 2, "generic": False, "unit": "mm", "pad_shape": "plain",
     "dims": [dim("outer", H, 8.7), dim("inner", H, 3.7), dim("pad_size", V, 3.5)]}], "outlines": [
    {"page": 1, "title": "Product Dimensions", "for_part": "yes", "pads_drawn": 2, "generic": False, "unit": "mm", "view": "bottom",
     "dims": [dim("lead_span", H, 7.8, None, 7.8), dim("lead_width", V, 2.1, 1.6, 2.6), dim("lead_length", H, 1.6, 1.1, 2.1)]}]}
COIL_PADS = land_of(3.7, 2.5, 3.5)


def coil(change=None, pads=COIL_PADS):
    d = copy.deepcopy(COIL)
    if change:
        change(d)
    return DC.verdict(pads, d)


def test_a_wide_pad_the_maker_prints_beside_its_lead_is_the_makers():
    v = coil()
    assert v["status"] == "maker" and v.get("own"), v


def test_a_wide_pad_is_no_proof_otherwise():
    assert coil(pads=land_of(3.7, 2.5, 3.2))["status"] != "maker"               # not the printed width
    assert coil(pads=land_of(3.5, 2.6, 3.5))["status"] != "maker"               # another size's gap
    narrow = lambda d: d["outlines"][0]["dims"].__setitem__(1, dim("lead_width", V, 1.5, 1.4, 1.6))
    assert not coil(narrow).get("own")                                          # more than twice the lead: another part's?
    sister = lambda d: d["lands"].append(dict(copy.deepcopy(d["lands"][0]), title="Recommended Layout B"))
    assert not coil(sister).get("own")
    assert not coil(lambda d: d["lands"][0].update(for_part="unclear")).get("own")
    assert not coil(lambda d: d["outlines"][0].update(page=2)).get("own")            # the two are on different pages
    long_ = lambda d: d["outlines"][0]["dims"].__setitem__(0, dim("lead_span", H, 5.0, None, 5.0))
    assert not coil(long_).get("own")                                           # a shorter sister's terminals


# ------------------------------------------------------------------ the look copied the whole land table (EEE-FK1C221P)
def sized(title, gap, long_, wide, fp="unclear", shape="plain"):
    return {"page": 2, "title": title, "for_part": fp, "pads_drawn": 2, "generic": False, "unit": "mm", "pad_shape": shape,
            "dims": [dim("inner", H, gap), dim("pad_size", H, long_), dim("pad_size", V, wide)]}


TABLE = [sized("Land, size D(\u00f86.3)", 1.8, 3.2, 1.6), sized("Land, size E(\u00f88x6.2L)", 2.2, 4.0, 1.6),
         sized("Land, size F(\u00f88x10.2L)", 3.1, 4.0, 2.0)]
ROW_E = {"row": {"row": "E (\u00f88x6.2L)", "page": 2}}


def by_row(pads=None, lands=TABLE, seen=ROW_E):
    return KL.judge_read(DC.verdict(pads or land_of(2.2, 4.0, 1.6), {"status": "read", "lands": lands, "outlines": []}), False, seen)


def test_the_copied_row_with_the_ordering_lines_label_is_the_parts():
    what, said = by_row()
    assert what == KL.FITS and "row E" in said, said


def test_a_copied_table_proves_no_other_row_and_no_other_pads():
    assert by_row(seen={})[0] == KL.HELD                               # no ordering line names a row
    assert by_row(seen={"row": dict(ROW_E["row"], page=3)})[0] == KL.HELD
    for row in ("F (\u00f88x10.2L)", "E", "E (\u00f88x6.2)x"):
        assert by_row(seen={"row": {"row": row, "page": 2}})[0] == KL.HELD, row
    for g, a, b in ((3.1, 4.0, 2.0), (2.2, 4.0, 1.8), (2.4, 4.0, 1.6), (5.1, 2.0, 4.0)):
        assert by_row(land_of(g, a, b))[0] == KL.HELD
    assert by_row(lands=[TABLE[0], sized("Land, size E(\u00f88x6.2L)", 2.5, 4.0, 1.6), TABLE[2]])[0] == KL.HELD    # the look's copy is another
    assert by_row(lands=[TABLE[0], sized("Land, size E(\u00f88x6.2L)", 2.2, 4.0, 1.6, shape="other")])[0] == KL.HELD
    assert by_row(lands=[dict(TABLE[0], for_part="yes"), *TABLE[1:]])[0] == KL.HELD    # it says another one is the part's


# ------------------------------------------------------------------ TI's package code in the orderable parts' table (LM75AIMM)
ROWS = ["Orderable part number | Package | Pins\nLM75AIM/NOPB Active Production SOIC (D) | 8 95 | TUBE\n"
        "LM75AIMM/NOPB Active Production VSSOP (DGK) | 8 1000 | SMALL T&R\n",
        "LM75AIMM/NOPB VSSOP DGK 8 1000 178.0 12.4 5.3 3.4 1.4 8.0 12.0 Q1\n"]


def titled(*titles, n=8, fp="unclear"):
    return {"status": "read", "lands": [{"title": t, "for_part": fp, "pads_drawn": n} for t in titles],
            "outlines": [{"title": t, "for_part": fp, "pads_drawn": n} for t in titles]}


def test_the_order_numbers_package_code_says_whose_a_drawing_is():
    assert S.package_code(ROWS, "LM75AIMM/NOPB") == ("DGK", 8) and S.package_code(ROWS, "LM75AIM/NOPB") == ("D", 8)
    got = S.by_code(titled("D0008A SOIC", "DGK0008A VSSOP"), ("DGK", 8))
    assert [d["for_part"] for d in got["lands"] + got["outlines"]] == ["no", "yes"] * 2


def test_a_code_that_does_not_settle_it_changes_nothing():
    assert S.package_code(ROWS, "LM75AIMMX/NOPB") is None and S.package_code(ROWS, "LM75AIMM") is None and S.package_code(ROWS, "") is None
    assert S.package_code(ROWS + ["LM75AIMM/NOPB Active SOIC (D) | 8"], "LM75AIMM/NOPB") is None       # two packages
    for d in (titled("D0008A", "Example board layout"), titled("D0008A", "DGK0008A", n=10), titled("D0008A", "DGK0008A", fp="no"),
              titled("D0008A", "DGK0008A", fp="yes"), titled("D0008A", "DGN0008A"), titled("D0008A", "DGK0010A")):
        assert S.by_code(d, ("DGK", 8)) == d
    assert S.by_code(titled("DGK0008A"), None) == titled("DGK0008A")


# ------------------------------------------------------------------ a terminal block's product data (1729128)
TERMINAL = ["1729128 MKDSN 1,5/ 2-5,08\nNumber of positions 2\nNumber of rows 1\nSolder pins per potential 1\nPitch 5.08 mm\n",
            "Hole diameter 1.3 mm\nPin layout Linear pinning\n"]
PLAN = {"status": "read", "outlines": [], "lands": [{"for_part": "yes", "generic": True, "pads_drawn": None, "pad_shape": "unclear", "unit": "mm",
                                                     "dims": [dim("pitch", H, 5.08), dim("hole", "both", 1.3)]}]}


def row(n=2, pitch=5.08, hole=1.3):
    return [pad(i * pitch, 0, 2.3, 2.3, hole=hole) for i in range(n)]


def test_the_product_data_counts_the_holes_of_a_broken_row():
    said = S.hole_row(TERMINAL, "1729128")
    assert said == {"positions": 2, "pitch": 5.08, "hole": 1.3}
    german = ["1729128\nPolzahl 2\nAnzahl der Reihen 1\nAnzahl L\u00f6tpins pro Potenzial 1\nRasterma\u00df 5,08 mm\n"
              "Bohrlochdurchmesser 1,3 mm\nPinlayout Lineares Pinning"]
    assert S.hole_row(german, "1729128") == said
    got = S.by_row(PLAN, said, row())["lands"][0]
    assert got["pads_drawn"] == 2 and not got["generic"]


def test_product_data_that_is_not_whole_or_another_parts_says_nothing():
    assert S.hole_row(TERMINAL, "1729131") is None and S.hole_row(TERMINAL, "172912") is None
    for old, new in (("rows 1", "rows 2"), ("potential 1", "potential 2"), ("Number of rows 1\n", ""), ("Hole diameter 1.3 mm\n", ""),
                     ("Linear", "Staggered"), ("positions 2", "positions 2\nNumber of positions 3")):
        assert S.hole_row([t.replace(old, new) for t in TERMINAL], "1729128") is None, old


def test_pads_or_a_plan_that_are_not_that_row_stay_as_they_were():
    said = S.hole_row(TERMINAL, "1729128")
    bent = [row()[0], pad(5.08, 1.0, 2.3, 2.3, hole=1.3)]
    for pads in (row(3), row(pitch=5.0), row(hole=1.1), bent):
        assert S.by_row(PLAN, said, pads) == PLAN
    for change in ({"for_part": "unclear"}, {"pads_drawn": 3}, {"unit": "in"},
                   {"dims": [dim("pitch", H, 5.0), dim("hole", "both", 1.3)]},
                   {"dims": PLAN["lands"][0]["dims"] + [dim("centres", V, 5.0)]}):
        plan = dict(PLAN, lands=[dict(PLAN["lands"][0], **change)])
        assert S.by_row(plan, said, row()) == plan
