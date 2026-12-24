"""What a finished land may still take from elsewhere when the look at the maker's drawing leaves one thing open (pilot of
2026-12-23), and the planted wrong lands that must stay held. The numbers are the ones printed on the makers' sheets."""
from ecadlib import drawing_check as DC, drawing_read as DR, kicad_land_check as KL, librarian as L
from tests.fixtures_lite import lite
from tests.test_drawing_check_1222 import H, SOIC_LAND, SOIC_LEADS, V, dim, pad, seen, soic, without
from tests.test_kicad_land_check_1222 import SEEN, _Run, _st


def four(cx, cy, w, h):
    return [pad(x * cx, y * cy, w, h, num=str(i + 1)) for i, (y, x) in enumerate([(1, -1), (1, 1), (-1, -1), (-1, 1)])]


def drawn(n, *dims, **k):
    return dict({"pads_drawn": n, "unit": "mm", "for_part": "yes", "page": 1, "generic": False, "dims": list(dims)}, **k)


def own(pads, land, *outlines, **k):
    v = DC.verdict(pads, seen(lands=[land], outlines=list(outlines), **k))
    assert v["status"] == "maker", v
    return v["own"]


SWITCH = four(3.15, 1.9, 1.7, 1.0)                    # TL3342
SWITCH_LAND = drawn(4, dim("outer", H, 8.0), dim("inner", H, 4.6), dim("outer", V, 4.8), dim("inner", V, 2.8))
SWITCH_BODY = drawn(4, dim("lead_span", H, 6.4), dim("body", H, 5.2), dim("body", V, 5.2), dim("lead_width", V, .5), dim("lead_pitch", V, 3.7))
COIL = [pad(-1, 0, 1, 3, "1"), pad(1, 0, 1, 3, "2")]  # VLS3015CX: body and terminals 3.0 +/- 0.2 on pads that end at 3.0
COIL_LAND = drawn(2, dim("pad_size", H, 1.0), dim("inner", H, 1.0), dim("pad_size", V, 3.0))
coil = lambda lo, v, hi: drawn(2, dim("body", H, v, lo, hi), dim("lead_span", H, v, lo, hi), dim("body", V, 3.0, 2.8, 3.2), dim("lead_length", H, .9))
ROW = [pad(x, 0, .4, 1.9, n) for x, n in ((-1.2, "1"), (0, "2"), (1.2, "3"))]                 # CSTNE8M00G55
ROW_LAND = drawn(3, dim("pad_size", H, .4), dim("gap", H, .8), dim("pad_size", V, 1.9), dim("pitch", H, 1.2))
ROW_BODY = drawn(3, dim("body", H, 3.2, 3.05, 3.35), dim("body", V, 1.3, 1.15, 1.45), dim("lead_span", V, 1.3, 1.15, 1.45),
                 dim("lead_width", H, .4, .3, .5), dim("lead_pitch", H, 1.2, 1.1, 1.3), view="bottom",
                 pins={"left": [], "right": [], "top": ["3", "2", "1"], "bottom": []})


def swap(d, i, new):
    return dict(d, dims=[new if k == i else x for k, x in enumerate(d["dims"])])


def test_the_makers_own_land_may_be_longer_than_ours():
    for pads, land, body in ((SWITCH, SWITCH_LAND, SWITCH_BODY), (COIL, COIL_LAND, coil(2.8, 3.0, 3.2)), (ROW, ROW_LAND, ROW_BODY)):
        assert own(pads, land, body), land
        assert DC.check_leads(pads, DC.in_mm(body))["status"] == "differs"                    # (as strict as before for a land taken by its name)
    assert DC.verdict(ROW, seen(lands=[ROW_LAND], outlines=[ROW_BODY]))["numbers"] == "match"


def test_an_outline_of_another_package_still_speaks_against_the_land():
    for bad in (swap(SWITCH_BODY, 4, dim("lead_pitch", V, 1.9)), swap(SWITCH_BODY, 4, dim("lead_pitch", V, 4.5)), swap(SWITCH_BODY, 0, dim("lead_span", H, 5.9)),
                swap(SWITCH_BODY, 0, dim("lead_span", H, 8.2)), without(SWITCH_BODY, 4), without(SWITCH_BODY, 3), dict(SWITCH_BODY, pads_drawn=5),
                swap(SWITCH_BODY, 3, dim("lead_width", V, 1.3)), dict(SWITCH_BODY, dims=SWITCH_BODY["dims"] + [dim("exposed_size", H, 2.0)])):
        assert not own(SWITCH, SWITCH_LAND, bad), bad
    for bad in (coil(3.0, 3.2, 3.4), coil(3.8, 4.0, 4.2), coil(1.0, 1.2, 1.4)):               # the next body up or down on this one's land
        assert not own(COIL, COIL_LAND, bad), bad
    for bad in (swap(ROW_BODY, 4, dim("lead_pitch", H, 1.0)), swap(ROW_BODY, 4, dim("lead_pitch", H, 2.5)), dict(ROW_BODY, pads_drawn=4),
                swap(ROW_BODY, 2, dim("lead_span", V, 2.4)), swap(ROW_BODY, 3, dim("lead_width", H, .8))):
        assert not own(ROW, ROW_LAND, bad), bad
    msop = dict(SOIC_LAND, dims=[dim("pad_size", H, 1.4), dim("pad_size", V, .42), dim("pitch", V, .65), dim("centres", H, 4.4)])
    assert not own(soic(cx=2.2, w=1.4, h=.42, pitch=.65), msop, dict(SOIC_LEADS, page=30))


def test_two_drawings_that_are_not_surely_of_one_part_are_not_excused():
    far = dict(SWITCH_BODY, page=2)
    assert not own(SWITCH, SWITCH_LAND, far) and not own(SWITCH, dict(SWITCH_LAND, page=None), dict(SWITCH_BODY, page=None))
    assert not own(SWITCH, SWITCH_LAND, SWITCH_BODY, SWITCH_BODY)
    assert not own(SWITCH, SWITCH_LAND, SWITCH_BODY, dict(SWITCH_BODY, for_part="unclear"))
    assert own(SWITCH, SWITCH_LAND, SWITCH_BODY, dict(SWITCH_BODY, for_part="no"))
    assert not own(SWITCH, SWITCH_LAND, dict(SWITCH_BODY, generic=True))
    v = DC.verdict(SWITCH, seen(lands=[SWITCH_LAND, dict(SWITCH_LAND, for_part="unclear")], outlines=[SWITCH_BODY]))
    assert not v["own"]


CONTACTS = "KiCad's Button_Switch_SMD:SW_SPST_Omron_B3FS-100xP (named after the MPN's series)"


def _check(**k):
    return dict({"source": "kicad land", "against": CONTACTS, "status": "agreed"}, **k)


def test_what_another_source_said_of_the_pads():
    check = lambda **k: _check(**dict({"housed": True}, **k))
    joins = [["1", "2"], ["3", "4"]]
    assert KL.witness({"checks": [check(joins=joins)]}) == {}                                  # which contact is which pin: not settled
    assert KL.witness({"checks": [check(joins=joins)]}, "two contacts") == {"numbers": CONTACTS}
    assert KL.witness({"checks": [check(pegs=True)]}) == {"numbers": CONTACTS, "pegs": CONTACTS}
    assert KL.witness({"checks": [check(joins=joins, pegs=True, housed=None)]}, "two contacts") == {}           # its housing sits elsewhere
    for bad in (check(status="disagreed"), check(source="second read"), check(against="KiCad's Package_TO_SOT_SMD:SOT-563 (the part search's device package)")):
        assert KL.witness({"checks": [dict(bad, pegs=True)]}, "two contacts") == {}
    row = {"source": "pdf land text", "against": "x", "status": "agreed"}
    assert KL.witness({"checks": [row]}) == {}
    assert KL.witness({"checks": [dict(row, land_row={"row": "E", "page": 2})]}) == {"row": {"row": "E", "page": 2}}


def test_each_witness_settles_only_its_own_question():
    maker = {"status": "maker", "land": "agrees", "own": True, "pads": 4, "numbers": "open", "page": 3}
    says = lambda v, seen, listed=True: KL.judge_read(dict(maker, **v), listed, seen)[0]
    assert says({}, {}) == KL.HELD and says({}, {"numbers": CONTACTS}) == KL.FITS
    for v in ({"numbers": "differs"}, {"own": False}, {"turned": True}, {"status": "differs"}, {"status": "unproven"}, {"pegs": 2, "pegs_drawn": True},
              {"status": "leads", "land": None}, {"status": "leads", "land": "unproven"}):
        assert says(v, {"numbers": CONTACTS}) == KL.HELD, v
    bare = {"numbers": "match", "pegs": 2}
    assert says(dict(bare, pegs_drawn=True), {"pegs": CONTACTS}) == KL.FITS
    for v, w in ((bare, {"pegs": CONTACTS}), (dict(bare, pegs_drawn=True), {}), (dict(bare, pegs_drawn=True), {"numbers": CONTACTS}),
                 (dict(bare, pegs_drawn=True, own=False), {"pegs": CONTACTS}), (dict(bare, pegs_drawn=True, numbers="open"), {"pegs": CONTACTS})):
        assert says(v, w) == KL.HELD, v


def _mod(rows):
    return '(footprint "x" ' + "".join(
        f'(pad "" np_thru_hole circle (at {x} {y}) (size {w} {w}) (drill {w}) (layers "*.Cu" "*.Mask"))' if not n else
        f'(pad "{n}" smd rect (at {x} {y}) (size {w} {h}) (layers "F.Cu" "F.Paste" "F.Mask"))' for n, x, y, w, h in rows) + ")"


BOSSED = [("1", -2.625, -.85, 1.55, 1.0), ("2", 2.625, -.85, 1.55, 1.0), ("3", -2.625, .85, 1.55, 1.0), ("4", 2.625, .85, 1.55, 1.0),
          ("", 0, -1.375, .75, .75), ("", 0, 1.375, .75, .75)]                                  # EVQ-PUL


@lite
def test_locating_holes_by_kicads_land_of_the_series():
    a = _mod(BOSSED)
    turned = _mod([(n, -y, x, h, w) for n, x, y, w, h in BOSSED])
    assert L.pegs_alike(a, a) and L.pegs_alike(a, turned)
    moved = lambda i, **k: _mod([tuple(k.get(f, v) for f, v in zip("nxywh", r)) if j == i else r for j, r in enumerate(BOSSED)])
    for bad in (moved(4, y=-1.325), moved(4, x=.05), moved(4, w=.9, h=.9), _mod(BOSSED[:5]), _mod(BOSSED[:4]), moved(0, x=-2.7)):
        assert not L.pegs_alike(a, bad)
    assert not L.pegs_alike(_mod(BOSSED[:4]), _mod(BOSSED[:4]))                                 # no hole: nothing was settled
    land = drawn(4, dim("outer", H, 6.8), dim("hole", "both", .75, .75, .85))
    assert DC.pegs_drawn(a, seen(lands=[land]))
    plain = drawn(4, dim("outer", H, 6.8))                                                      # the sister with no bosses
    for lands in ([plain], [land, plain], [dict(land, for_part="no")], [dict(land, for_part="unclear")], [drawn(4, dim("hole", "both", 1.0))],
                  [dict(land, dims=land["dims"] + [dim("hole", "both", 1.2)])], []):
        assert not DC.pegs_drawn(a, seen(lands=lands)), lands
    cc = {"status": "self-checked", "checks": []}
    ref = "Button_Switch_SMD:Panasonic_EVQPUL_EVQPUC"
    kicad = lambda t: t.replace('(pad "3"', '(pad "1"').replace('(pad "2"', '(pad "0"').replace('(pad "4"', '(pad "2"').replace('(pad "0"', '(pad "2"')
    against = lambda t: L.series_land_check(cc, a, [(ref, kicad(t))], [["1", "3"], ["2", "4"]])
    assert against(a)[0]["checks"][-1].get("pegs")
    near = against(moved(4, y=-1.325))                                                          # the same land by the wider limit
    assert near and "pegs" not in near[0]["checks"][-1]


def _housed(rows, x1, y1, x2, y2):
    box = lambda layer, e: f'(fp_rect (start {x1 - e} {y1 - e}) (end {x2 + e} {y2 + e}) (stroke (width 0.1) (type solid)) (fill none) (layer "{layer}"))'
    ps = [(r[1] + s * r[3] / 2, r[2] + s * r[4] / 2) for r in rows for s in (-1, 1)]
    a, b, c, d = min(x1, *(p[0] for p in ps)), min(y1, *(p[1] for p in ps)), max(x2, *(p[0] for p in ps)), max(y2, *(p[1] for p in ps))
    court = f'(fp_rect (start {a - .25} {b - .25}) (end {c + .25} {d + .25}) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))'
    return _mod(rows)[:-1] + box("F.Fab", 0) + court + ")"


def test_joined_pads_say_nothing_of_a_housing_that_sits_elsewhere():
    """EVQ-PUL02K: the pads are the same from either end, the read's housing was not where KiCad's is, and it was released."""
    joins = [["1", "3"], ["2", "4"]]
    twin = [({"3": "1", "4": "2"}.get(r[0], r[0]), *r[1:]) for r in BOSSED]
    ref = ("Button_Switch_SMD:Panasonic_EVQPUL_EVQPUC", _housed(twin, -2.35, -2.75, 2.35, 1.75), "named after the MPN's series")
    level = (ref[0], _housed(twin, -2.35, -1.75, 2.35, 1.75), ref[2])

    def seen_(box, kicad):
        got = L.series_land_check({"status": "self-checked", "checks": []}, _housed(BOSSED, *box), [kicad], joins)
        assert got and got[0]["checks"][-1]["joins"]
        return KL.witness(got[0], "two contacts")
    assert set(seen_((-2.35, -1.75, 2.35, 1.75), level)) == {"numbers", "pegs"} == set(seen_((-2.4, -1.85, 2.4, 1.85), level))
    for box in ((-2.35, -1.75, 2.35, 1.75), (-2.35, -1.75, 2.35, 2.75), (-2.35, -2.75, 2.35, 1.75)):       # (which end it is, joined numbers do not say)
        assert seen_(box, ref) == {}, box
    for box in ((-1.35, -1.75, 3.35, 1.75), (-2.35, -2.75, 2.35, 2.75), (-1.75, -2.35, 1.75, 2.35)):       # beside the middle, another size, turned
        assert seen_(box, level) == {}, box
    bare = _mod(BOSSED)
    assert KL.witness(L.series_land_check({"status": "self-checked", "checks": []}, bare, [level], joins)[0], "two contacts") == {}


def test_a_land_table_row_stands_in_for_letters_only():
    can = [pad(-3.1, 0, 4.0, 1.6, "1"), pad(3.1, 0, 4.0, 1.6, "2")]                             # EEE-FK1E101P
    std, vib = drawn(2, for_part="unclear", generic=True, page=2, pad_shape="plain"), drawn(2, for_part="unclear", generic=True, page=2, pad_shape="other")
    row = {"row": {"row": "E (ø8x6.2L)", "page": 2}}
    says = lambda lands, seen_=row, pads=can, **k: KL.judge_read(DC.verdict(pads, seen(lands=lands, **k)), False, seen_)[0]
    assert says([std, vib]) == KL.FITS and says([std, vib], {}) == KL.HELD
    for lands in ([vib], [dict(std, page=3)], [dict(std, for_part="no")], [dict(std, pads_drawn=3)], [std, drawn(2, dim("inner", H, 2.2))],
                  [std, drawn(2, dim("inner", H, 4.6))], []):
        assert says(lands) == KL.HELD, lands
    assert says([std], outlines=[drawn(2, dim("lead_span", H, 20.0), dim("lead_width", V, .9))]) == KL.HELD       # the leads stand off these pads
    assert says([std], pads=can + [pad(0, 5, 1, 1, "3")]) == KL.HELD


@lite
def test_a_witness_of_other_pads_is_no_witness(monkeypatch):
    v = {"status": "maker", "land": "agrees", "own": True, "pads": 4, "numbers": "open"}
    text = _mod(BOSSED[:4])
    monkeypatch.setattr(DC, "verdict", lambda pads, ds, named=False, bare=0: dict(v))
    for mark, held in ((KL.land_print(text, ""), False), (KL.land_print(_mod(BOSSED[1:4]), ""), True), (None, True)):
        run, st = _Run(SEEN), _st("datasheet:https://x/y.pdf", pads_listed=True, land_witness={"numbers": CONTACTS, "land": mark})
        (run.out / "land.kicad_mod").write_text(text, encoding="utf-8")
        run.kicad_land_drawn(st, {"name": "x", "parameters": []}, {}, {})
        assert bool(st["verify"]) is held, mark


PROSE = "This page describes how the device behaves over temperature and supply voltage in words. " * 30
SHEET = "\nFor the most current package drawings, please see the Packaging Specification\nDimension Limits Units MILLIMETERS\n"


def test_pages_by_the_lead_count_an_outline_name_carries():
    """24AA02E48T-I/OT, a SOT-23-5: the 8-lead SOIC and the 6-lead SOT-23 were sent, its own first sheet with the lead span was not."""
    def package(name):
        return ["TOP VIEW SEATING PLANE SEE SHEET 2\n" + name + SHEET, name + SHEET + "Overall Width E 2.80 BSC\nLead Pitch e 0.95 BSC\n",
                "RECOMMENDED LAND PATTERN\n" + name + SHEET + "Contact Pitch E 0.95 BSC\nContact Pad Width X 0.60\n"]
    texts = [PROSE] * 10 + package("8-Lead Plastic Small Outline (SN) [SOIC]") + package("5-Lead Plastic Small Outline Transistor (OT) [SOT-23]") + \
        package("6-Lead Plastic Small Outline Transistor (OT, OTY) [SOT-23]") + [PROSE] * 5
    assert set(DR.pages(texts, "X", "SOT-23-5")) == {14, 15, 16} and set(DR.pages(texts, "X", "SOT-23-6")) == {17, 18, 19}
    both = DR.pages(texts, "X", "SOT-23-8")                                                      # that size is not drawn: none is dropped
    assert {14, 15, 16} & set(both) and {17, 18, 19} & set(both)


def test_pages_that_say_what_the_number_orders():
    """PTS645SM43SMTR92 LFS: the G type's and the J type's lands were sent, the page that says which one SMTR92 is was not."""
    lands = ["SMT G Type PCB LAYOUT 9.5 6.4 " + PROSE, "SMT J Type PCB LAYOUT 6 4.5 " + PROSE]
    key = "Ordering Number\nHow to order\nOrdering Information\nSMTR92: Surface mount G-type\nJSMTR92: Surface mount J-type"
    texts = [PROSE] * 3 + lands + [PROSE, key, "PTS645SM43SMTR92 LFS Gull Wing 4.3 mm"] + [PROSE] * 3
    assert DR.pages(texts, "PTS645SM43SMTR92 LFS") == [4, 5, 7, 8]
    assert not {7, 8} & set(DR.pages(texts, "PTS645SM43SMTR92 LFS", "SOIC-8"))                    # (its package has a name to choose by)
    one = [PROSE if t is lands[1] else t for t in texts]
    assert not {7, 8} & set(DR.pages(one, "PTS645SM43SMTR92 LFS"))                                # (one land: nothing to choose)
    assert len(DR.pages([lands[0]] * 9 + texts, "PTS645SM43SMTR92 LFS")) == DR.MAX_PAGES


@lite
def test_the_release_gate_asks_which_end_is_which(monkeypatch):
    asked = []
    monkeypatch.setattr(DC, "verdict", lambda pads, ds, named=False, bare=0, ends=False: asked.append(ends) or dict(
        {"status": "maker", "land": "agrees", "own": True, "pads": 2, "numbers": "open" if ends else None}, **({"ends": True} if ends else {})))
    for ends in (True, False):
        run, st = _Run(SEEN), _st("datasheet:https://x/y.pdf", pads_listed=True, pads_ends=ends)
        (run.out / "land.kicad_mod").write_text(_mod(BOSSED[:2]), encoding="utf-8")
        run.kicad_land_drawn(st, {"name": "x", "parameters": []}, {}, {})
        assert asked[-1] is ends and bool(st["verify"]) is ends
