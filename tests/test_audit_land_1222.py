"""Code audit 2026-12-21, the land area: a land that does not fit its own body is wrong, not "could not check" (DS1); the
functions that lift a hold are run to their yes and to the wrong case each must refuse (T2, T4); a listing's words that
are not the plain outline's count (REL-13); a land read from the bottom view (REL-18); a read that is mostly not its
own PDF's dimension table (DS6). Offline, synthetic: python3 -m tests.run_all test_audit_land_1222"""
import copy, tempfile
from pathlib import Path

from ecadlib import crosscheck as CC, datasheet as D, footprint_check as FC, footprint_gen as F, holds as HL, \
    kicad_import as K, land_text as LT, librarian as L, rules as RU, stdparts as SP
from tests.land_draw import land_sheet
from tests.test_visual_check import make_pdf

COIL = {"name": "L_7.3x6.6", "package_type": "molded", "pin_count": 2, "body_length": 7.3, "body_width": 6.6,
        "height_max": 3.0, "land": {"pad_length": 2.5, "pad_width": 3.5, "pad_center": 3.1}}


def coil(**land):
    return dict(copy.deepcopy(COIL), land=dict(COIL["land"], **land))


def built(spec):
    return F.build(spec, RU.density_for(spec, RU.DEFAULTS))[0]


# ---------------------------------------------------------------- DS1: the land against its own body
WRONG_LANDS = (("the whole distance taken for half of it", {"pad_center": 6.2}, "a span of"),
               ("inches marked mm", {"pad_length": 0.098, "pad_width": 0.138, "pad_center": 0.122}, "a span of"),
               ("pads pushed out past the body", {"pad_length": 1.2, "pad_center": 4.4}, "mostly outside the body"),
               ("pads that touch", {"pad_length": 3.3, "pad_center": 1.6}, "the pads would touch"))


def test_a_land_that_cannot_be_the_reads_own_body_disagrees():
    for what, land, why in WRONG_LANDS:
        v = LT.check({}, coil(**land))
        assert v["status"] == "disagreed" and why in v["why"], (what, v)
        rec = CC.land_printed({"data": make_pdf(["Nothing about the land here"]), "part": "X"}, {"spec": coil(**land)})
        assert rec["status"] == "disagreed" and rec["disagreed"][0]["field"] == "land" and "body" in rec["against"], rec
    assert LT.check({}, coil())["status"] == "unchecked"            # a land that fits, and no drawing to compare
    assert LT.check({}, coil(pad_length=4.0, pad_center=2.4))["status"] == "unchecked"   # long pads: a doubt, no slip
    # leads reach out of the body: the same numbers say nothing there
    assert LT.check({}, dict(coil(pad_center=6.2), package_type="gullwing"))["status"] == "unchecked"


def test_a_doubled_land_is_held_whatever_a_second_read_agrees_on():
    from tests.test_cross_1222 import message, run
    dims = {"body_length": 7.3, "body_width": 6.6}
    pdf = make_pdf(["Nothing about the land here"])
    pads = lambda c: {"unit": "mm", "view": "top", "y_axis": "up", "origin": "center", "pads": [
        {"number": "1", "x": -c, "y": 0, "w": 2.5, "h": 3.5}, {"number": "2", "x": c, "y": 0, "w": 2.5, "h": 3.5}]}
    ends = [{"num": "1", "name": "1"}, {"num": "2", "name": "2"}]
    for via in ("assistant", "sync"):
        cc, _ = run(coil(pad_center=6.2), ends, lambda asked: message("molded", 2, dims, ends, pads(6.2)), via, data=pdf)
        assert cc["status"] == "disagreed" and not cc.get("agreeing_reads"), cc         # both reads made the same slip
        cc, _ = run(coil(), ends, lambda asked: message("molded", 2, dims, ends, pads(3.1)), via, data=pdf)
        assert cc["status"] == "agreed" or cc.get("agreeing_reads"), cc                 # the right land goes out


# ---------------------------------------------------------------- T2 / T4: what lifts a hold, its yes and its no
class Run(L.Run):
    def __init__(self, data=None):
        self.out, self.rules, self.http, self.data = Path(tempfile.mkdtemp()), RU.DEFAULTS, None, data

    def datasheet_pdf(self, *a):
        return self.data, "the maker's PDF"


OTHER_LANDS = (("0.4 mm shorter pads", {"pad_length": 2.1}), ("0.2 mm further out", {"pad_center": 3.3}),
               ("a narrower pad", {"pad_width": 3.0}), ("turned a quarter", {"pad_length": 3.5, "pad_width": 2.5}))


def test_kicad_land_confirmed_lifts_the_hold_for_the_same_land_only():
    hold = "footprint L_X chosen by footprint named after the MPN"

    def ask(kicad, **res):
        r = Run()
        (r.out / "x.kicad_mod").write_text(built(kicad), encoding="utf-8")
        st = {"verify": [hold, "another hold"], "tried": [], "footprint": {"source": "kicad:Inductor_SMD:L_X",
                                                                           "kicad_mod": "x.kicad_mod"}}
        return r.kicad_land_confirmed(st, dict({"spec": coil(), "needs_review": []}, **res)), st
    yes, st = ask(coil())
    assert yes is True and st["verify"] == ["another hold"] and "confirmed against" in st["tried"][-1], st
    for what, land in OTHER_LANDS:                    # (audit mutant NR01: compared with nothing)
        no, st = ask(coil(**land))
        assert no is False and hold in st["verify"] and "still held" in st["tried"][-1], (what, st)
    no, st = ask(coil(), needs_review=["the PDF does not seem to name XYZ"])     # another part's PDF confirms nothing
    assert no is False and hold in st["verify"], st
    no, st = ask(coil(), spec={k: v for k, v in COIL.items() if k != "land"})    # pads by IPC: not the maker's land
    assert no is False and hold in st["verify"], st


def test_series_land_agrees_needs_kicads_own_land_to_be_the_reads():
    def ask(kicad):
        r = Run()
        (r.out / "x.kicad_mod").write_text(built(coil()), encoding="utf-8")
        lands = {f"Inductor_SMD:L_ACME_XYZ73-{i}": built(k) for i, k in enumerate(kicad)}
        lib = type("Lib", (), {"series_lands": lambda self, *a: list(lands)})()
        r.kicad, keep = (lambda: lib), K.load_footprint
        K.load_footprint = lambda ref, http=None: (lands[ref], None)
        st = {"verify": [], "tried": [], "maker": "ACME", "found": {},
              "footprint": {"source": "datasheet:u", "kicad_mod": "x.kicad_mod"}}
        res = {"cross_check": {"status": "self-checked", "mode": "auto", "checks": []}, "needs_review": [], "spec": coil()}
        try:
            return r.series_land_agrees(st, res, {"part": "XYZ73-2R2M"})["cross_check"], st
        finally:
            K.load_footprint = keep
    cc, st = ask([coil()])
    assert cc["status"] == "agreed" and cc["checks"][-1]["source"] == "kicad land" and "independent" in st["tried"][-1], st
    for what, land in OTHER_LANDS:                    # (audit mutant NR04: the read's land compared with itself)
        cc, st = ask([coil(**land)])
        assert cc["status"] == "self-checked" and "is not the read's land" in st["tried"][-1], (what, cc, st)
        cc, st = ask([coil(), coil(**land)])          # the series name finds two lands: which is the part's is not told
        assert cc["status"] == "self-checked", (what, cc)


def test_kicads_near_land_does_not_answer_a_drawing_that_prints_another():
    """IHLP1616BZER2R2M11: the read took the printed gap for the pad width. KiCad's land lies within lands_agree's
    tolerance of the misread, and it released the part while its second read was still to come."""
    sheet, _, _ = land_sheet(2.5, 3.5, 3.7)           # pad length, pad width, gap (centres 6.2 apart)
    near = coil(pad_length=2.55)
    built_near, kicad = built(near), [("Inductor_SMD:L_ACME_XYZ73", built(coil()), "named after the MPN's series")]
    for spec, clash in ((near, True), (coil(), False)):
        rec = CC.land_printed({"data": sheet.pdf(), "part": "XYZ73-2R2M"}, {"spec": spec})
        assert bool(rec.get("contradicts")) is clash, rec
        cc = {"status": "self-checked", "checks": [rec]}
        assert bool(L.series_land_check(cc, built(spec), kicad)) is not clash, rec
    no_drawing = {"status": "self-checked", "checks": []}      # the lands do agree: only the drawing objects
    assert L.series_land_check(no_drawing, built_near, kicad)


def test_kicads_land_confirms_a_read_only_within_the_narrow_limit():
    """Nothing else may have looked at the read (a drawing that is a picture, a second read still to come), so a land
    0.1 mm off KiCad's is a misread as likely as another drawing (stress test 2026-12-22: NRS4018, TPS61023)."""
    cc, ref = {"status": "self-checked", "checks": []}, "Inductor_SMD:L_ACME_XYZ73"
    kicad = [(ref, built(coil()), "named after the MPN's series")]
    for off, near in (({}, True), ({"pad_width": 3.55}, True), ({"pad_center": 3.15}, True),
                      ({"pad_width": 3.56}, False), ({"pad_length": 2.4}, False), ({"pad_center": 3.17}, False)):
        assert bool(L.series_land_check(cc, built(coil(**off)), kicad)) is near, off
        assert L.lands_agree(built(coil(**off)), built(coil()))[0], off     # (the wider limit other callers keep)
    pads = lambda dx: ("(footprint x " + " ".join(f'(pad "{n}" smd rect (at {x} {y}) (size 1 0.6) (layers F.Cu))'
                       for n, x, y in zip(dx, (-3, 3, -3, 3), (-1, -1, 1, 1))) + ")")
    joined, read = [{"1", "2"}, {"3", "4"}], pads("1234")
    assert L.read_land_agrees(read, pads("1122"), joined)[0]                # a switch: the pads one contact joins
    assert not L.read_land_agrees(read.replace("(at 3 1)", "(at 3.2 1)"), pads("1122"), joined)[0]


def test_check_pdf_agrees_with_the_drawings_land_only():
    sheet, _, _ = land_sheet(2.5, 3.5, 3.7)           # pad length, pad width, gap (centres 6.2 apart)
    pdf = sheet.pdf()
    v = LT.check_pdf(pdf, coil(), "XYZ73-2R2M")
    assert v["status"] == "agreed" and v["page"] == 1 and v["printed"]["pad width"] == "3.5", v
    for what, land in OTHER_LANDS + tuple((w, x) for w, x, _ in WRONG_LANDS):   # (audit mutants NR05, NR06)
        v = LT.check_pdf(pdf, coil(**land), "XYZ73-2R2M")
        assert v["status"] != "agreed", (what, v)
    assert LT.check_pdf(make_pdf(["no drawing"]), coil(), "XYZ73-2R2M")["status"] == "unchecked"


def test_a_turned_land_does_not_agree_when_the_body_rule_doubts_the_true_one():
    # older item B-A6 (2026-11-23): the true land ends 1.2 mm short of a 12.5 mm body, so it stays a doubt, and the
    # same land read a quarter turned fitted the body and "agreed" by its numbers. Each number has its role from the
    # drawing's lines since 2026-12-07
    body = {"body_length": 12.5, "body_width": 12.5}
    for along, across, gap in ((2.5, 3.2, 5.1), (2.2, 3.2, 5.3), (3.0, 4.2, 4.0)):
        for upright in (False, True):
            pdf = land_sheet(along, across, gap, upright=upright)[0].pdf()
            for l, w in ((across, along), (gap, across), (across, gap)):
                for c in (gap + along, gap + across, across + along):
                    bad = dict(coil(pad_length=l, pad_width=w, pad_center=c / 2), **body)
                    assert LT.check_pdf(pdf, bad, "X73-1")["status"] != "agreed", (along, across, gap, l, w, c)


def test_pinout_agrees_reads_the_parts_own_pin_table():
    def ask(rows, key="NMOS:GSD", package="SOT-23-3"):
        pdf = rows and make_pdf(["ZXT4003 N-channel MOSFET, SOT-23", "Pin description SOT-23\nPin Symbol Description\n" + rows])
        st = {"tried": [], "verify": [], "footprint": {"source": "standard:Package_TO_SOT_SMD:SOT-23"}, "found": {}}
        text, name = SP.symbol_text(key, "ZXT4003")
        return Run(pdf).pinout_agrees(st, {}, {}, {"src_package": package}, "ZXT4003", text, name), st
    yes, st = ask("1 G Gate\n2 S Source\n3 D Drain")
    assert yes is True and "confirmed" in st["tried"][-1], st
    for rows in ("1 G Gate\n2 D Drain\n3 S Source", "1 S Source\n2 G Gate\n3 D Drain",      # another order
                 "The pinout is drawn on page 9", None):                                      # (NR02: no table, no PDF)
        no, st = ask(rows)
        assert no is False and not any("confirmed:" in t for t in st["tried"]), (rows, st)


def test_diode_order_needs_one_order_of_this_package():
    def ask(first, second, land="SOT-23", mpn="ZXD99"):
        st = {"tried": [], "footprint": {"source": f"standard:Package_TO_SOT_SMD:{land}"}}
        row = {"src_mpn": mpn}
        return Run(make_pdf([first, second])).diode_order(st, {}, {}, row, mpn, "D"), st
    front = "ZXD99 switching diode\nSOT-23\nCASE 318\nSTYLE 8"
    table = "SOT-23\nCASE 318\nSTYLE 8:\nPIN 1. ANODE\n2. NO CONNECTION\n3. CATHODE"
    got, st = ask(front, table)
    assert got == "ANK", (got, st)
    for what, a, b, land in (
            ("no order", "ZXD99 switching diode SOT-23", "Typical curves", "SOT-23"),
            ("two styles named", front + "\nCASE 318\nSTYLE 9", table, "SOT-23"),
            ("a common cathode pair", front, table.replace("2. NO CONNECTION", "2. ANODE"), "SOT-23"),
            ("the table of another package", front.replace("SOT-23", "TO-92").replace("318", "29"),
             table.replace("SOT-23", "TO-92").replace("318", "29"), "SOT-23")):   # (audit mutant NR07)
        got, st = ask(a, b, land)
        assert got is None and "do not settle" in st["tried"][-1], (what, got, st)


def test_diode_order_refuses_a_datasheet_with_two_orders():
    from ecadlib import pin_text as PT
    keep, PT.diode_orders_pdf = PT.diode_orders_pdf, lambda *a, **k: ["ANK", "KNA"]          # (audit mutant NR03)
    try:
        st = {"tried": [], "footprint": {"source": "standard:Package_TO_SOT_SMD:SOT-23"}}
        assert Run(b"%PDF").diode_order(st, {}, {}, {"src_mpn": "ZXD99"}, "ZXD99", "D") is None
    finally:
        PT.diode_orders_pdf = keep


# ---------------------------------------------------------------- REL-13: the listing's words for leads and body
FORMED = "TO-226-3, TO-92-3 (TO-226AA) (Formed Leads)"


def test_a_listing_with_formed_leads_names_no_plain_land():
    assert L.case_or_device_land("TO-226-3, TO-92-3 (TO-226AA)", "TO-92-3") == "TO-92_Inline"
    assert L.case_or_device_land("TO-252-3, DPAK (2 Leads + Tab), SC-63", "TO-252-3") == "TO-252-2"
    for case in (FORMED, "TO-92-3 Long Body", "TO-220-3 (Bent Leads)", "SOT-23-3 Flat Leads"):
        assert L.case_or_device_land(case, "") is None and SP.case_said(case) == case, case
        assert L.case_or_device_land("", case) is None, case
    assert SP.case_said("TO-226-3, TO-92-3 (TO-226AA)") == "" and SP.case_said('8-SOIC (0.154", 3.90mm Width)') == ""


def test_a_land_the_listing_contradicts_waits_for_a_person():
    def ask(said, land, line=None, **row):
        lib = "Package_TO_SOT_THT" if "92" in land else "Package_TO_SOT_SMD"
        st = {"footprint": {"source": f"standard:{lib}:{land}"}, "symbol": {"source": "kicad:X:Y"}, "verify": [], "tried": [],
              "kicad_pair": True}
        item = {"parameters": [{"name": "Manufacturer Part Number", "value": "KSP99ATA"}], "footprint": {}}
        return L.package_unconfirmed(st, item, line or {}, dict({"src_package_said": said, "src_description": "TRANS TO92"}, **row), "Q")
    assert "formed" in ask(FORMED, "TO-92_Inline")
    assert "3 leads beside the tab" in ask("TO-252-4, DPAK (3 Leads + Tab)", "TO-252-2")       # REL-13b
    assert ask(FORMED, "TO-92_Inline_Wide") is None                                             # KiCad's land for them
    assert ask("TO-252-3, DPAK (2 Leads + Tab), SC-63", "TO-252-2") is None
    assert ask("TO-252-3, DPAK (2 Leads + Tab), SC-63", "TO-252-3_TabPin2") is None             # a pad to spare
    assert ask("", "TO-92_Inline") is None
    assert ask(FORMED, "TO-92_Inline", src_several="yes") is None                               # nobody's listing
    # the case is plain and the words beside it are not
    loose = "TRANS NPN 40V TO92-3 formed lead ammo pack"
    assert "listing of KSP99ATA says formed leads" in ask("", "TO-92_Inline", src_description=loose)
    assert "the BOM description says formed leads" in ask("", "TO-92_Inline", line={"description": loose})
    assert "the BOM footprint says formed leads" in ask("", "TO-92_Inline", line={"footprint": "TO-92 (Formed Leads)"})
    assert ask("", "TO-92_Inline_Wide", src_description=loose) is None and ask("", "TO-252-2", src_description=loose) is None
    assert ask("", "TO-92_Inline", src_description="IC VREF LOW OFFSET TO92-3, lead free") is None


# ---------------------------------------------------------------- REL-18: a land read from the bottom view
def land(pads, **kw):
    n = len({p[0] for p in pads})
    t = {"unit": "mm", "view": "top", "y_axis": "up", "origin": "center",
         "pads": [dict(zip(("number", "x", "y", "w", "h"), p)) for p in pads]}
    return dict({"name": "X", "package_type": "custom", "pin_count": n, "body_length": 5.0, "body_width": 6.0,
                 "height_max": 1.0, "pad_table": t}, **kw)


def mirrored(pads):
    return [(n, -x, y, w, h) for n, x, y, w, h in pads]


POWER3 = [("1", -0.65, -0.95, 0.4, 0.5), ("2", 0.65, -0.95, 0.4, 0.5), ("3", 0, 0.35, 1.6, 1.1)]
POWER5 = [(str(i + 1), -1.905 + 1.27 * i, -2.8, 0.7, 1.0) for i in range(4)] + [("5", 0, 0.6, 4.4, 4.0)]
ROW = [(str(i + 1), -2.0 + i, 1.5, 0.5, 1.2) for i in range(5)] + [("6", -3.5, -1, 1.5, 2), ("7", 3.5, -1, 1.5, 2)]


def test_a_row_of_leads_and_one_big_pad_turn_one_way():
    for pads in (POWER3, POWER5):
        for q in range(4):                            # the drawing's way up says nothing
            def turn(p, q=q):
                n, x, y, w, h = p
                for _ in range(q):
                    x, y, w, h = -y, x, h, w
                return n, x, y, w, h
            assert FC.row_and_tab_turn(built(land([turn(p) for p in pads]))) is True, (pads, q)
            assert FC.row_and_tab_turn(built(land([turn(p) for p in mirrored(pads)]))) is False, (pads, q)
    tab2 = [("1", -2.28, -3, 1.2, 2), ("2", 0, -3, 1.2, 2), ("3", 2.28, -3, 1.2, 2), ("2", 0, 3, 6, 6)]
    assert FC.row_and_tab_turn(built(land(tab2, pin_count=3))) is True                 # a tab that is pin 2 again
    assert FC.row_and_tab_turn(built(land(mirrored(tab2), pin_count=3))) is False
    assert FC.row_and_tab_turn(built(land(ROW))) is None                               # a connector's row: no direction
    assert FC.row_and_tab_turn(built(land(mirrored(POWER3))), same=[["1", "2"]]) is None   # two anodes: either way


def test_a_mirrored_land_two_reads_agree_on_is_not_released():
    plain, below = make_pdf(["Land pattern"]), make_pdf(["Land pattern", "Outline\nBOTTOM VIEW"])
    ask = lambda spec, data=plain, **cc: L.mirror_doubt({"spec": spec, "cross_check": cc}, {"data": data})
    assert ask(land(POWER3), below) is None and ask(land(POWER5), below) is None       # the rule read it and passed it
    assert "clockwise" in ask(land(mirrored(POWER3))) and "clockwise" in ask(land(mirrored(POWER5)))
    assert ask(land(mirrored(POWER3), same_net=[["1", "2"]])) is None
    assert ask(land(ROW)) is None and "page 2 prints a bottom view" in ask(land(ROW), below)
    assert ask(land(ROW[:5], pin_count=5), below) is None                               # one plain row: turned round it
    two = [("1", -2, 0, 1, 2), ("1", 2, 0, 1, 2), ("2", 0, 2, 1, 1)]
    assert ask(land(two, pin_count=2), below) is None                                   # is its own mirror image
    assert ask(land(ROW), below, checks=[{"source": "kicad land", "status": "agreed"}]) is None
    assert ask({"package_type": "molded", "land": COIL["land"]}, below) is None         # no pad table


# ---------------------------------------------------------------- DS6: a read that is not its own table
def off_table(k):
    dim = lambda lab, v: {"label": lab, "min": None, "nom": v, "max": None, "unit": "mm", "page": 1, "figure": ""}
    true = {"body_length": ("D", 5.0), "body_width": ("E", 4.0), "pitch": ("e", 0.5), "lead_span": ("H", 6.0),
            "terminal_length": ("L", 0.6), "terminal_width": ("b", 0.2)}
    table = {"page": 1, "unit": "mm", "rows": {lab: {"min": None, "nom": v, "max": None, "span": False} for lab, v in true.values()}}
    names = list(true)[::-1]
    pkg = {n: dim(true[n][0], round(true[n][1] * (1.3 if n in names[:k] else 1), 3)) for n in true}
    review = []
    D.table_check(dict(pkg, package_type="gullwing"), [table], 0, review)
    return review


def test_table_check_says_so_however_much_of_the_read_is_wrong():
    assert off_table(0) == []
    for k in range(1, 7):                             # (4, 5 and 6 of 6 wrong were silent)
        assert off_table(k), k
    assert not any(HL.TABLE_OFF in r for r in off_table(3)) and HL.TABLE_OFF in off_table(4)[0] and len(off_table(6)) == 1


def test_a_read_that_is_mostly_not_its_table_needs_more_than_a_second_read():
    line = off_table(5)
    ask = lambda *checks: L.table_doubt({"needs_review": line, "cross_check": {"checks": list(checks)}})
    second = {"source": "second read", "status": "agreed"}
    assert ask(second) and ask(second, {"source": "kicad land", "status": "disagreed"})
    assert ask(second, {"source": "standard table", "status": "agreed", "via": CC.READ_NAME})   # the read's own name
    assert ask({"source": "standard table", "status": "agreed"}) is None                        # a family sheet's other
    assert ask(second, {"source": "kicad land", "status": "agreed"}) is None                    # package: the read is right
    assert L.table_doubt({"needs_review": off_table(3), "cross_check": {}}) is None


# ---------------------------------------------------------------- DS1, second step: what else the pads stand on
def test_a_thermal_land_read_the_other_way_round_is_not_compared_by_the_exposed_pad():
    so8 = {"package_type": "gullwing", "name": "SOIC-8-1EP", "pin_count": 8, "pitch": 1.27, "body_length": 3.9,
           "body_width": 4.9, "lead_span": 6.0, "terminal_length": 0.7, "terminal_width": 0.41, "unresolved": [],
           "exposed_pad": {"length": 2.41, "width": 3.3},
           "land": {"pad_length": 1.6, "pad_width": 0.6, "pad_center": 2.7, "ep_across": 2.62, "ep_along": 3.51}}
    assert "ep_land" not in CC.build_fields(so8)
    turned = dict(so8, land=dict(so8["land"], ep_across=3.51, ep_along=2.62))
    assert not F.thermal_land_small(turned) and "ep_land" in CC.build_fields(turned)
    assert CC.uncompared(CC.critical(turned), [{"source": "second read", "status": "agreed", "agreed": [],
                                                "compared": CC.build_fields(so8)}]) == ["ep_land"]


def test_a_headers_printed_hole_needs_a_source_that_gives_it():
    from tests.test_cross_1222 import message, run
    head = {"package_type": "pin_header", "name": "PinHeader_1x02", "pin_count": 2, "rows": 1, "pitch": 2.54, "drill": 0.88,
            "body_length": 5.08, "body_width": 2.54, "unresolved": []}
    ends = [{"num": "1", "name": "1"}, {"num": "2", "name": "2"}]
    answer = lambda pads: message("pin_header", 2, {"pitch": 2.54, "body_length": 5.08, "body_width": 2.54}, ends)
    for via in ("assistant", "sync"):
        cc, _ = run(head, ends, answer, via)
        assert cc["status"] == "self-checked" and not cc.get("agreeing_reads"), cc      # (the true hole is 1.1)
        cc, _ = run({k: v for k, v in head.items() if k != "drill"}, ends, answer, via)
        assert cc["status"] == "agreed" or cc.get("agreeing_reads"), cc                  # sized by the pin: as before


def read_built(said, name, at, **row):
    """listing_clash for a land built from a datasheet read that called its package `name`; at: where its pads are."""
    text = "(footprint x " + " ".join(f'(pad "{i + 1}" thru_hole circle (at {x} {y}) (size 1.2 1.2) (drill .8) (layers "*.Cu"))'
                                      for i, (x, y) in enumerate(at)) + ")"
    st = {"footprint": {"source": "datasheet:https://x.com/a b.pdf"}, "read_package": {"name": name}}
    item = {"parameters": [{"name": "Manufacturer Part Number", "value": "2N3904TAR"}]}
    return L.listing_clash(st, item, dict({"src_package_said": said}, **row), text) or ""


def test_a_read_of_the_straight_drawing_for_a_part_listed_with_formed_leads():
    """onsemi's TO-92 sheets draw the straight and the formed leads (holes 1.27 and 2.54 mm apart): a listing that says formed
    was asked of KiCad's lands only (2026-12-23). The pads show which one was built, and a name is no proof against them."""
    line = lambda n, step: [(i * step, 0) for i in range(n)]
    two = lambda n, step: [(i * step, 5 * (i % 2)) for i in range(n)]
    for name in ("TO-92", "TO-92 formed leads", "TO-92, straight leads (formed leads option)"):
        assert "says formed" in read_built(FORMED, name, line(3, 1.27)), name
    for name in ("TO-92", "TO-92 Ammo Pack", "LEADFORMED"):
        assert not read_built(FORMED, name, line(3, 2.54)) and not read_built(FORMED, name, [(0, 0), (1.27, 1.27), (2.54, 0)])
    assert not read_built(FORMED, "TO-92", line(3, 1.27), src_several="yes")
    assert not read_built("", "TO-92", line(3, 1.27))
    # only the form is drawn, in two rows, whatever the read calls it; a TO-220-5 in one row is the straight one
    assert not read_built("Multiwatt-15 (Vertical, Bent and Staggered Leads)", "Multiwatt15", two(15, 1.27))
    assert not read_built("TO-220-11 (Formed Leads)", "NDF0011B", two(11, 1.7))
    assert "formed" in read_built("TO-220-5 (Formed Leads)", "TO-220-5", line(5, 1.7))
    long_ = "TO-226-3, TO-92-3 Long Body"
    assert "long body" in read_built(long_, "TO-92", line(3, 1.27))
    for name in ("TO-92MOD", "TO-92L", "TO-92 (long body)", "LSTM"):
        assert not read_built(long_, name, line(3, 1.27)), name
    both = long_ + " (Formed Leads)"                                                             # every form is answered
    assert read_built(both, "TO-92 Long Body", line(3, 1.27)) and read_built(both, "TO-92 formed", line(3, 2.54))
    assert not read_built(both, "TO-92L", line(3, 2.54))


def test_more_leads_beside_the_tab_than_the_read_built():
    five = "TO-263-6, D2PAK (5 Leads + Tab), TO-263BA"
    assert "5 leads beside the tab" in read_built(five, "TO-263-2", [(0, 0), (5, 0), (2, 9)])
    assert not read_built("TO-252-3, DPAK (2 Leads + Tab), SC-63", "DPAK", [(0, 0), (5, 0), (2, 9)])
    # places in the row of leads, not numbers and not the tab's pieces or vias
    def land(n, extra, number=lambda i: i + 1):
        return [(number(i), i * 1.27, 0, .8, 2, 0, 0, 0) for i in range(n)] + extra
    tab = [("T", 2, 8, 10, 9, 0, 0, 0)]
    vias = [("T", 1 + i, 7 + j, .6, .6, .3, .3, .3) for i in range(3) for j in range(3)]
    quarters = [("T", 1 + 5 * i, 6 + 5 * j, 4, 4, 0, 0, 0) for i in (0, 1) for j in (0, 1)]
    for copper in (tab, tab + vias, quarters):
        assert SP.not_the_form_read(five, "TO-263-2", land(2, copper)) and not SP.not_the_form_read(five, "TO-263", land(5, copper))
        assert SP.not_the_form_read("TO-263-3, D2PAK (2 Leads + Tab)", "H2PAK-7", land(7, copper)) and SP.not_the_form_read(five, "", land(7, copper))
        assert not SP.not_the_form_read("TO-263-8, D2PAK (7 Leads + Tab)", "H2PAK-7", land(7, copper, lambda i: min(i, 1)))


def test_a_listing_says_surface_mount_and_the_footprint_is_drilled_or_the_other_way_round():
    """Many connectors, switches and capacitors are sold in both forms, a letter apart and on one sheet (2026-12-23)."""
    def fp(*pads):
        return "(footprint x " + " ".join(
            f'(pad "{n}" {"thru_hole" if d else "smd"} circle (at {i} 0) (size 1.6 1.6) {"(drill 1)" if d else ""} (layers "{"*.Cu" if d else "F.Cu"}"))'
            for i, (n, d) in enumerate(pads)) + ' (pad "" np_thru_hole circle (at 0 5) (size 1 1) (drill 1) (layers "*.Cu")))'

    def ask(said, text, **row):
        st = {"footprint": {"source": "datasheet:https://x.com/a.pdf"}}
        item = {"parameters": [{"name": "Manufacturer Part Number", "value": "S4B-PH-SM4-TB"}]}
        return L.listing_clash(st, item, dict({"src_dims": f"size=x | mounting={said}"}, **row), text)
    smd, tht, both = fp((1, 0), (2, 0)), fp((1, 1), (2, 1)), fp((1, 0), (2, 1))
    assert "says surface mount" in ask("Surface Mount, Right Angle", tht) and "says through hole" in ask("Through Hole", smd)
    for said, text in (("Surface Mount", smd), ("Through Hole", tht), ("Surface Mount", both), ("Through Hole", both),
                       ("Surface Mount, Through Hole", tht), ("Board Edge", smd), ("Chassis Mount", tht), ("", tht)):
        assert ask(said, text) is None, said
    pegs = fp((1, 0), (2, 0), ("MP", 1))                       # Molex 43650-0410's drilled pegs do not make it its through-hole sister
    assert "says through hole" in ask("Through Hole", pegs) and ask("Surface Mount", pegs) is None
    vias = fp((1, 0), (2, 0), (3, 0), (3, 1), (3, 1))          # a thermal pad and its vias, of one number
    assert "says through hole" in ask("Through Hole", vias) and ask("Surface Mount", vias) is None
    odd = tht.replace("(at 0 0)", "(at 0 0 30)", 1).replace("(drill 1)", "(drill oval 1 2)", 1)
    assert ask("Surface Mount", odd) is None                   # a slot at an odd angle: nothing compared, no hold
    assert ask("Surface Mount", tht, src_several="yes") is None and L.listing_clash({}, {}, None, tht) is None
    from ecadlib import release_check as RC
    note = ask("Surface Mount", tht)
    assert RC._doubt(note) == (["footprint"], "", "datasheet:https://x.com/a.pdf")


def test_a_connectors_listing_counts_its_positions_and_gives_its_pitch():
    """A series sheet has every size in one table: two reads that take the same wrong row agree with each other (2026-12-23)."""
    def fp(n, pitch, rows=1, extra="", name=lambda i: i + 1):
        return "(footprint x " + " ".join(f'(pad "{name(i)}" smd rect (at {i // rows * pitch:g} {i % rows * 3}) (size .3 1) (layers "F.Cu"))'
                                          for i in range(n)) + extra + ")"

    def ask(text, positions="4", pitch='0.049" (1.25mm)', more=" | connector=Header | contact=Male Pin", **row):
        st = {"footprint": {"source": "datasheet:https://x.com/a.pdf"}}
        item = {"parameters": [{"name": "Manufacturer Part Number", "value": "0532610471"}]}
        return L.listing_clash(st, item, dict({"src_dims": f"positions={positions} | pitch={pitch}{more}"}, **row), text)
    mp = '(pad "MP" smd rect (at -2 3) (size 2 2) (layers "F.Cu")) (pad "MP" smd rect (at 6 3) (size 2 2) (layers "F.Cu"))'
    assert ask(fp(4, 1.25)) is None and ask(fp(4, 1.25, extra=mp)) is None
    assert "4 positions (the footprint has 5)" in ask(fp(5, 1.25)) and "has 3" in ask(fp(3, 1.25, extra=mp))
    assert "a pitch of 1.25 mm (the footprint has 1)" in ask(fp(4, 1.0)) and "0.625" in ask(fp(4, .625)) and ask(fp(4, 2.5))
    assert ask(fp(10, .4, rows=2), "10", '0.016" (0.40mm)') is None
    assert ask(fp(16, .5, name=lambda i: f"A{i}"), "24", '0.020" (0.50mm)') is None                    # USB-C
    switch = fp(8, 2.54, rows=2)
    assert ask(switch, "4", '0.100" (2.54mm)', "") is None and ask(switch, "4", '0.100" (2.54mm)')     # a DIP switch; a header
    assert ask(fp(6, 2.54), "8", '0.100" (2.54mm)', " | connector=Header | loaded=6") is None
    assert ask(fp(5, 1.25), pitch="") is None and ask(fp(5, 1.25), src_several="yes") is None and ask(fp(5, 1.25), "4 (2 x 2)") is None
    mm = '0.100" (2.54mm)'
    assert ask(fp(2, 2.54, rows=2), "2", mm, " | connector=Header | rows=2") is None                   # 2x01: no neighbour along the pitch
    assert ask(fp(2, 2.0), "2", mm, " | connector=Header | rows=1") and ask(fp(4, 2.5), "4", mm)        # 2.50 is not 2.54
    vias = ' (pad "4" thru_hole circle (at 3.75 .3) (size .5 .5) (drill .2) (layers "*.Cu"))'
    assert ask(fp(4, 1.25, extra=vias)) is None                                                        # a power pad's vias
    assert ask(fp(8, 1.25, rows=2, name=lambda i: i // 2 + 1), "8", more=" | rows=2 | connector=Card Edge") is None       # one number for both sides
    assert ask(fp(8, 1.27, name=lambda i: i + 1 if i < 2 else i + 3), "10") is None                    # 3 and 4 left out for the key
    pole = "(footprint x " + " ".join(f'(pad "{i // 3 + 1}" thru_hole circle (at {i * 2.5} 0) (size 2 2) (drill 1) (layers "*.Cu"))'
                                      for i in range(9)) + ")"
    assert ask(pole, "3", '0.295" (7.50mm)', " | connector=Terminal Block") is None                    # three pins a pole
    tabs = ' (pad "5" smd rect (at -2 3) (size 2 2) (layers "F.Cu")) (pad "6" smd rect (at 6 3) (size 2 2) (layers "F.Cu"))'
    assert ask(fp(4, 1.25, extra=tabs)) is None and "has 5" in ask(fp(3, 1.25, extra=tabs))            # numbered tabs are no positions
    from ecadlib import release_check as RC
    assert RC._doubt(ask(fp(5, 1.25))) == (["footprint"], "", "datasheet:https://x.com/a.pdf")


def test_a_listings_lead_spacing_is_the_distance_of_the_two_holes():
    def ask(said, apart, case="", n=2, **row):
        text = "(footprint x " + " ".join(f'(pad "{i + 1}" thru_hole circle (at {i * apart} 0) (size 1.6 1.6) (drill .8) (layers "*.Cu"))'
                                          for i in range(n)) + ")"
        st = {"footprint": {"source": "datasheet:https://x.com/a.pdf"}, "read_package": {"name": "radial can"}}
        item = {"parameters": [{"name": "Manufacturer Part Number", "value": "ECA-1VM101I"}]}
        return L.listing_clash(st, item, dict({"src_dims": f"lead_spacing={said}", "src_package_said": case}, **row), text)
    assert "a lead spacing of 5 mm (the footprint has 2.5)" in ask('0.197" (5.00mm)', 2.5) and ask('0.197" (5.00mm)', 5.08) is None
    assert ask('0.197" (5.00mm)', 5, "Radial, Can (Formed Leads)") is None and ask("", 5, "Radial, Can (Formed Leads)")
    assert ask("", 2.5) is None and ask('0.197" (5.00mm)', 2.5, n=3) is None and ask('0.197" (5.00mm)', 2.5, src_several="yes") is None
