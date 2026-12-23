"""Finished pads held against the maker's drawing (drawing_check) and the blind look that copies it (drawing_read)."""
import copy
import json
import pathlib
import tempfile

from ecadlib import drawing_check as DC, drawing_read as DR, kicad_land_check as KL
from tests.fixtures_lite import lite


def pad(x, y, w, h, num="", ep=False):
    return {"num": num, "c": (x, y), "s": (w, h), "hole": (0.0, 0.0), "ep": ep}


def soic(cx=2.7, w=1.55, h=.6, pitch=1.27, n=4, ep=None):
    pads = [pad(s * cx, (i - (n - 1) / 2) * pitch, w, h) for s in (-1, 1) for i in range(n)]
    return pads + ([pad(0, 0, *ep, ep=True)] if ep else [])


def qfn(c=1.9, l=.8, w=.3, pitch=.5, n=4, ep=1.7):
    a = [(i - (n - 1) / 2) * pitch for i in range(n)]
    return [pad(s * c, y, l, w) for s in (-1, 1) for y in a] + [pad(x, s * c, w, l) for s in (-1, 1) for x in a] + \
        [pad(0, 0, ep, ep, ep=True)]


def dim(kind, axis, value=None, lo=None, hi=None):
    return {"kind": kind, "axis": axis, "value": value, "min": lo, "max": hi}


H, V = "horizontal", "vertical"
SOIC_LAND = {"pads_drawn": 8, "unit": "mm", "for_part": "yes", "page": 30, "dims": [
    dim("pad_size", H, 1.55), dim("pad_size", V, .6), dim("pitch", V, 1.27), dim("centres", H, 5.4)]}
SOIC_LEADS = {"pads_drawn": 8, "unit": "mm", "for_part": "yes", "page": 29, "dims": [
    dim("lead_span", H, None, 5.8, 6.2), dim("lead_width", V, None, .31, .51), dim("lead_length", H, None, .4, 1.27),
    dim("lead_pitch", V, 1.27), dim("body", V, None, 4.8, 5.0)]}
QFN_LAND = {"pads_drawn": 17, "unit": "mm", "dims": [
    dim("pad_size", H, .8), dim("pad_size", V, .3), dim("pad_size", V, .8), dim("pad_size", H, .3), dim("pitch", V, .5),
    dim("pitch", H, .5), dim("outer", H, 4.6), dim("outer", V, 4.6), dim("exposed_size", H, 1.7), dim("exposed_size", V, 1.7)]}


def turned(pads):
    return [dict(p, c=(-p["c"][1], p["c"][0]), s=(p["s"][1], p["s"][0])) for p in pads]


def status(pads, d, one=DC.check):
    return one(pads, DC.in_mm(d))["status"]


def without(d, i):
    return dict(d, dims=[x for k, x in enumerate(d["dims"]) if k != i])


def test_the_makers_own_copper_agrees_also_turned():
    assert status(soic(), SOIC_LAND) == "agrees"
    assert status(turned(soic()), SOIC_LAND) == "agrees"
    assert status(qfn(), QFN_LAND) == "agrees"


def test_a_wrong_land_never_agrees():
    for bad in (soic(cx=2.6), soic(w=1.7), soic(h=.55), soic(pitch=1.2), soic(n=5), soic(ep=(2, 3)), soic(cx=2.475, w=1.95)):
        assert status(bad, SOIC_LAND) == "differs", bad[0]
    assert status(soic(pitch=1.25), SOIC_LAND) == "unproven"      # too near to call another, too far to prove
    for bad in (qfn(c=1.8), qfn(l=.7), qfn(w=.25), qfn(pitch=.4), qfn(ep=1.5), qfn(c=1.95, l=.7)):
        assert status(bad, QFN_LAND) == "differs", bad[0]


def test_a_pad_larger_than_a_printed_minimum_contradicts_nothing_and_proves_nothing():
    """Keystone prints its battery holder's land as "7.3 MIN.", KiCad's pads are 7.5: held as not the maker's (2026-12-23)."""
    least = {"pads_drawn": 2, "unit": "mm", "dims": [dim("outer", H, 86.0, 86.0), dim("pad_size", H, 7.3, 7.3), dim("pad_size", V, 6.4, 6.4)]}
    two = lambda out, w, h: [pad(s * (out - w) / 2, 0, w, h) for s in (-1, 1)]
    assert status(two(86.0, 7.3, 6.4), least) == "agrees"
    assert status(two(86.88, 7.5, 6.5), least) == "unproven"
    for bad in (two(85.5, 7.3, 6.4), two(86.88, 7.0, 6.5), two(86.88, 7.5, 6.0), two(88, 7.5, 6.5), two(86.88, 8.5, 6.5)):
        assert status(bad, least) == "differs", bad[0]
    exact = dict(least, dims=[dict(d, min=None) for d in least["dims"]])
    small = {"pads_drawn": 2, "unit": "mm", "dims": [dim("pad_size", H, .8, .8), dim("pad_size", V, .95, .95), dim("outer", H, 2.45, 2.45)]}
    assert status(two(2.45, .8, .95), small) != "differs" and status(two(2.6, .9, 1.0), small) == "unproven"
    assert status(two(2.85, 1.025, 1.4), small) == "differs"         # the next size up: 0805 pads on an 0603 drawing (stress test of #499)
    assert status(two(86.88, 7.5, 6.5), exact) == "differs"          # printed without MIN: another size is another land


def test_what_no_printed_number_fixes_is_unproven():
    for i in range(4):
        got = DC.check(soic(), DC.in_mm(without(SOIC_LAND, i)))
        assert got["status"] == "unproven" and got["why"], i
    assert status(soic(), dict(SOIC_LAND, pads_drawn=None)) == "unproven"
    assert status(soic(), dict(SOIC_LAND, dims=[])) == "unproven"
    # a pad's length read as the row distance: the number is printed, but it measures something else
    mixed = copy.deepcopy(SOIC_LAND)
    mixed["dims"][3] = dim("outer", H, 5.4)
    assert status(soic(), mixed) == "differs"


def test_a_series_drawing_does_not_count_the_pads():
    d = dict(SOIC_LAND, pads_drawn=10)
    assert status(soic(), d) == "differs"
    assert status(soic(), dict(d, generic=True)) == "agrees"
    assert status(soic(pitch=1.0), dict(d, generic=True)) == "differs"


def test_inches_and_mils():
    d = {"pads_drawn": 8, "unit": "in", "dims": [dim("pad_size", H, .061), dim("pad_size", V, .024), dim("pitch", V, .05),
                                                 dim("centres", H, .213)]}
    assert status(soic(cx=2.705), d) == "agrees"
    assert status(soic(cx=2.8), d) == "differs"


def test_every_lead_on_its_pad():
    kicad = soic(cx=2.475, w=1.95)                    # KiCad's SOIC-8: not TI's copper, and right
    for pads in (kicad, turned(kicad), soic()):
        assert status(pads, SOIC_LEADS, DC.check_leads) == "agrees"
    narrow, wide = soic(cx=2.0, w=1.2), soic(cx=4.65, w=2.05)   # SSOP-like, SOIC wide
    for bad in (narrow, wide, soic(cx=2.475, w=1.95, pitch=.65), soic(cx=2.475, w=1.95, pitch=2.54), soic(n=3),
                soic(h=.3), soic(w=4.0, cx=2.4), soic(h=1.6, w=1.95, cx=2.475), soic(cx=2.475, w=1.95, ep=(2, 2))):
        assert status(bad, SOIC_LEADS, DC.check_leads) == "differs", bad[0]


def test_short_pads_are_a_fault_not_an_open_question():
    """The way round in which no printed span reaches a pad has no fault to report: it must not win (KiCad thread
    2026-12-22: HC49 lands 0.2 mm short came out unproven)."""
    can = {"pads_drawn": 2, "unit": "mm", "dims": [dim("lead_span", H, None, 12.9, 13.3), dim("lead_width", V, .8),
                                                   dim("lead_length", H, None, 3.0, 4.0)]}
    good, short = [pad(-4.55, 0, 4.5, 1.4), pad(4.55, 0, 4.5, 1.4)], [pad(-4.25, 0, 4.5, 1.4), pad(4.25, 0, 4.5, 1.4)]
    assert status(good, can, DC.check_leads) == "agrees"
    assert status(short, can, DC.check_leads) == "differs"
    assert status(turned(short), can, DC.check_leads) == "differs"


def test_a_missing_lead_length_needs_pad_inside_the_tip():
    d = without(SOIC_LEADS, 2)
    assert status(soic(cx=2.475, w=1.95), d, DC.check_leads) == "agrees"
    assert status(soic(cx=3.05, w=.6), d, DC.check_leads) != "agrees"
    assert status(soic(cx=2.475, w=1.95), dict(d, dims=[*d["dims"], dim("lead_length", H, None, .2, None)]), DC.check_leads) == "agrees"
    for i in (0, 1, 3):
        assert status(soic(cx=2.475, w=1.95), without(SOIC_LEADS, i), DC.check_leads) == "unproven", i


def seen(**k):
    return dict({"status": "read", "why": "", "lands": [], "outlines": [], "pages": [29, 30]}, **k)


def test_verdict():
    kicad, off = soic(cx=2.475, w=1.95), soic(cx=2.0, w=1.2)
    both = seen(lands=[SOIC_LAND], outlines=[SOIC_LEADS])
    v = DC.verdict(soic(), both)
    assert (v["status"], v["land"], v["page"]) == ("maker", "agrees", 30)
    v = DC.verdict(kicad, both)
    assert (v["status"], v["land"], v["leads"], v["page"]) == ("leads", "differs", "agrees", 29)
    assert DC.verdict(off, both)["status"] == "differs"
    v = DC.verdict(kicad, seen(lands=[SOIC_LAND]))
    assert (v["status"], v["land"]) == ("unproven", "differs")
    assert DC.verdict(soic(), seen())["status"] == "none"
    for s, want in (("none", "none"), ("waiting", "waiting")):
        v = DC.verdict(soic(), {"status": s, "why": "no key"})
        assert v["status"] == want and v["why"] == ["no key"]


def test_another_packages_drawing_is_no_evidence():
    other, unsaid = dict(SOIC_LAND, for_part="no"), dict(SOIC_LAND, for_part="unclear")
    assert DC.verdict(soic(), seen(lands=[other]))["status"] == "none"
    assert DC.verdict(soic(), seen(lands=[unsaid]))["status"] == "maker"            # the only one there is
    assert DC.verdict(soic(), seen(lands=[unsaid, dict(QFN_LAND, for_part="unclear")]))["status"] == "unproven"
    v = DC.verdict(soic(cx=2.6), seen(lands=[unsaid]))
    assert v["status"] == "unproven" and v["land"] == "unproven"
    # the drawing that says it is this part's settles it, whatever the others would allow
    assert DC.verdict(soic(), seen(lands=[dict(QFN_LAND, for_part="yes"), unsaid]))["status"] == "differs"


def test_the_land_has_another_number_of_pads():
    """TMP117AIDRVR: the leads and the drawn thermal pad fit KiCad's 7 pads, but TI solders only 6."""
    kicad = soic(cx=2.475, w=1.95, ep=(2, 3))
    leads = dict(SOIC_LEADS, pads_drawn=9, dims=[*SOIC_LEADS["dims"], dim("exposed_size", H, 2), dim("exposed_size", V, 3)])
    assert DC.verdict(kicad, seen(outlines=[leads]))["status"] == "leads"
    assert DC.verdict(kicad, seen(outlines=[leads], lands=[SOIC_LAND]))["status"] == "differs"
    assert DC.verdict(kicad, seen(outlines=[leads], lands=[dict(SOIC_LAND, generic=True)]))["status"] == "leads"


def test_a_thermal_pad_on_a_sheet_of_its_own():
    """BQ25601RTWR: TI draws the package on one sheet and its exposed pad on the next, both for this part."""
    kicad = soic(cx=2.475, w=1.95, ep=(2, 2.9))
    main = dict(SOIC_LEADS, pads_drawn=9)
    pad_sheet = {"pads_drawn": 9, "unit": "mm", "for_part": "yes", "page": 31, "dims": [dim("exposed_size", H, 2), dim("exposed_size", V, 2.9)]}
    assert DC.verdict(kicad, seen(outlines=[main]))["status"] == "differs"
    assert DC.verdict(kicad, seen(outlines=[main, pad_sheet]))["status"] == "leads"


def test_leads_through_the_board_are_not_judged():
    tht = [dict(p, hole=(1.0, 1.0)) for p in soic(n=2)]
    assert status(tht, dict(SOIC_LEADS, pads_drawn=5), DC.check_leads) == "unproven"


def test_how_far_off_the_printed_land():
    v = DC.verdict(soic(cx=2.475, w=1.95), seen(lands=[SOIC_LAND]))
    assert v["land"] == "differs" and abs(v["off"] - .45) < .001
    assert DC.verdict(soic(), seen(lands=[SOIC_LAND]))["off"] is None
    assert DC.verdict(soic(n=1), seen(lands=[dict(SOIC_LAND, pads_drawn=2)]))["off"] is None      # it has no pitch at all


def test_pads_of_a_built_footprint():
    text = """(footprint "x" (version 20221018) (generator ecadlib) (layer "F.Cu")
  (pad "1" smd rect (at 1 2) (size 0.6 1.0) (layers "F.Cu" "F.Mask" "F.Paste"))
  (pad "2" smd rect (at 3 2) (size 0.6 1.0) (layers "F.Cu" "F.Mask" "F.Paste")))"""
    got = DC.pads_of(text)
    assert [(p["num"], round(p["c"][0], 3), round(p["c"][1], 3), p["ep"]) for p in got] == [("1", -1, 0, False), ("2", 1, 0, False)]


# ------------------------------------------------------------------------------------------- the look itself
def answer(**k):
    dims = [dict(x, text="x", sure=True, **{q: "" if x[q] is None else str(x[q]) for q in ("value", "min", "max")})
            for x in SOIC_LAND["dims"]]
    land = {"page": 2, "title": "D0008A", "for_part": "yes", "pads_drawn": 8, "generic": False, "unit": "mm",
            "pad_shape": "plain", "dims": dims}
    return dict({"lands": [land], "outlines": [], "notes": ""}, **k)


def message(a, stop="end_turn"):
    return {"stop_reason": stop, "content": [{"type": "text", "text": a if isinstance(a, str) else json.dumps(a)}]}


def test_parse():
    got = DR.parse(message(answer()), [29, 30])
    assert got["lands"][0]["page"] == 30 and got["lands"][0]["pads_drawn"] == 8
    assert DC.verdict(soic(), dict(got, status="read"))["status"] == "maker"
    a = answer()
    a["lands"][0]["dims"][0]["sure"] = False          # not sure of a digit: proves nothing
    assert DC.verdict(soic(), dict(DR.parse(message(a), [29, 30]), status="read"))["status"] == "unproven"
    a = answer()
    a["lands"][0]["dims"][0]["value"] = "1,55"
    assert DR.parse(message(a), [])["lands"][0]["dims"][0]["value"] == 1.55
    a["lands"][0]["dims"][0]["value"] = "1.55 or 1.65"
    assert len(DR.parse(message(a), [])["lands"][0]["dims"]) == 3


def test_a_broken_answer_is_no_pass():
    for m in (message("no json"), message([]), message({"lands": 5, "outlines": []}), message(answer(), "max_tokens"),
              message(answer(lands=[{"unit": "furlong", "dims": []}])), message(answer(lands=[7]))):
        try:
            DR.parse(m)
        except DR.Unavailable:
            continue
        raise AssertionError(m)


class FakeReader:
    cfg, model, effort = {}, "claude-sonnet-5-6", "high"

    def __init__(self, say):
        self.say, self.asked = say, []

    def _page_texts(self, data, digest):
        return ["cover", "electrical", "text", "more", "Package outline", "EXAMPLE BOARD LAYOUT land pattern example"]

    def pin_drawing_message(self, job, model, headers, body, key, n, purpose):
        self.asked.append((key, body, purpose))
        if isinstance(self.say, Exception):
            raise self.say
        return message(self.say)


def looked(say, **job):
    from ecadlib import pdf_render as PR
    old, PR.render_png = PR.render_png, lambda pdf, p, dpi=110, **k: b"png%d" % p
    try:
        r = FakeReader(say)
        return DR.read(r, dict({"data": b"%PDF-x", "part": "NE555DR"}, **job), "Package_SO:SOIC-8"), r
    finally:
        PR.render_png = old


def test_read_is_blind_and_keyed():
    a = answer()
    a["lands"][0]["page"] = 1
    got, r = looked(a)
    assert got["status"] == "read" and got["lands"][0]["page"] == got["pages"][0] and 6 in got["pages"]
    key, body, purpose = r.asked[0]
    assert key.startswith("pads-") and purpose == "pad_drawing"
    said = json.dumps(body["messages"][0]["content"][-1])
    assert "NE555DR" in said and "SOIC-8" in said and "1.55" not in said


def test_pages():
    prose = "This page describes how the device behaves over temperature and supply voltage in words. " * 30
    texts = [prose] * 10 + ["(9-1) SG2016CAN Recommended Footprint", "(9-2) SG-210STF Units: mm " + prose] + [prose] * 10
    assert 11 in DR.pages(texts, "SG-210STF") and 12 not in DR.pages(texts, "SG-210STF")
    assert {11, 12} <= set(DR.pages(texts, "SG-210STF", cited=[12, 99, None]))
    assert DR.pages(["a", "b"]) == [1, 2] and DR.pages([]) == []


def test_pages_of_the_size_that_is_built():
    """ATTINY1616-SNR (12-23): the 14-pin SOIC and the VQFN of its sheet were sent, the 20-pin SOIC was not."""
    prose = "This page describes how the device behaves over temperature and supply voltage in words. " * 30
    tail = "\nFor the most current package drawings, please see the Packaging Specification\nDimension Limits Units MILLIMETERS\n"
    drawn = "TOP VIEW SIDE VIEW SEATING PLANE" + tail + "Overall Width E 10.30 BSC\nLead Pitch e 1.27 BSC\n"
    land = "RECOMMENDED LAND PATTERN" + tail + "Contact Pitch E 1.27 BSC\nContact Pad Width X 0.60\nContact Pad Length Y 2.00\n"

    def soics(n, name):
        return [f"39.{n} {name}\n" + drawn, "Sheet 2 of 2\n" + drawn, land]

    def sheet(*names):
        return [prose] * 10 + [p for i, x in enumerate(names) for p in soics(i + 2, x)] + [prose] * 10

    texts = sheet("14-Pin SOIC", "20-Pin SOIC", "24-Pin VQFN")
    got = DR.pages(texts, "ATTINY1616-SNR", "SOIC-20W_7.5x12.8mm_P1.27mm")
    assert {14, 15, 16} <= set(got) and not {11, 17} & set(got), got
    got = DR.pages(texts, "ATTINY1614-SSNR", "SOIC-14_3.9x8.7mm_P1.27mm")
    assert {11, 12, 13} <= set(got) and not {14, 17} & set(got), got
    assert 11 in DR.pages(sheet("14-Pin SOIC", "16-Pin SOIC"), "X", "SOIC-20W_7.5x12.8mm_P1.27mm")   # own size not drawn: as before


def test_the_part_named_as_its_own_package_is_no_package():
    r = FakeReader(answer())
    from ecadlib import pdf_render as PR
    was, PR.render_png = PR.render_png, lambda *a, **k: b"png"
    try:
        DR.read(r, {"data": b"%PDF-x", "part": "SG-210STF"}, "SG-210STF")
    finally:
        PR.render_png = was
    assert "Package:" not in json.dumps(r.asked[0][1]["messages"])


def test_no_answer_is_said_and_never_a_pass():
    from ecadlib import datasheet as D
    got, _ = looked(DR.Unavailable("no key"))
    assert got["status"] == "none" and got["why"] == "no key"
    got, _ = looked(D.AssistantPending("waiting for your assistant"))
    assert got["status"] == "waiting"
    got, r = looked(answer(), data=None)
    assert got["status"] == "none" and not r.asked
    for d in (got,):
        assert DC.verdict(soic(), d)["status"] == "none"


def test_the_assistants_request_folder():
    from ecadlib import ds_assistant as DA
    job = {"part": "NE555DR", "key": "pads-0123456789abcdef"}
    name = DA.folder("nowhere", job).name
    assert name.startswith("NE555DR-pads-") and DA.kind_of(name) == "pads" and "pads" in DA.KIND_SAYS


# ------------------------------------------------------------------------- a read whose pads are all that waits
def land_drawn(monkeypatch, lands, pads=None, spec=None, status="self-checked", via=None, mode="release", prov=None, holes="", **cc):
    from ecadlib import librarian as L
    text = "".join(f'(pad "{i + 1}" smd rect (at {p["c"][0]} {p["c"][1]}) (size {p["s"][0]} {p["s"][1]}) (layers "F.Cu"))'
                   for i, p in enumerate(pads or soic())) + holes
    out = pathlib.Path(tempfile.mkdtemp())
    (out / "land.kicad_mod").write_text(f'(footprint "x" {text})', encoding="utf-8")
    monkeypatch.setattr(L, "read_confirmed", lambda res, *a, **k: res["cross_check"]["status"] == "agreed" and "yes")

    class Run(L.Run):
        def __init__(self):
            self.out, self.rules, self.asked = out, None, 0
            self.reader, self.cfg = self, {"agreeing_reads": mode}

        def drawings(self, job, package):
            self.asked += 1
            return dict(seen(lands=lands), **({"via": via} if via else {}))

        def plain_symbol(self, *a):
            return None
    run = Run()
    st = {"name": "x", "verify": [], "tried": [], "footprint": {"source": "datasheet:u", "kicad_mod": "land.kicad_mod"}}
    land_drawn.st = st
    res = {"spec": spec or {"package_type": "gullwing", "pin_count": 8}, "cross_check": dict({"mode": "auto", "status": status, "checks": []}, **cc)}
    land_drawn.drawn = {}
    run.land_drawn(st, res, {"part": "P", **({"prov": prov} if prov else {})}, ["footprint", "symbol"], land_drawn.drawn)
    land_drawn.record = res["cross_check"]
    return res["cross_check"]["status"], run.asked


@lite
def test_the_makers_printed_land_confirms_a_read(monkeypatch):
    assert land_drawn(monkeypatch, [SOIC_LAND]) == ("agreed", 1)
    assert not land_drawn.drawn.get("land")
    assert land_drawn(monkeypatch, [SOIC_LAND], status="unchecked") == ("agreed", 1)
    assert land_drawn(monkeypatch, [SOIC_LAND], pads=soic(cx=2.5)) == ("self-checked", 1)
    assert land_drawn.drawn["land"]                       # (told to the second model: it settles nothing then)
    peg = '(pad "" np_thru_hole circle (at 0 0) (size .75 .75) (drill .75) (layers "*.Cu" "*.Mask"))'
    assert land_drawn(monkeypatch, [SOIC_LAND], holes=peg) == ("self-checked", 1)       # where the peg goes was not compared
    # the read may have taken the same drawing of another package, or the same series without a count
    assert land_drawn(monkeypatch, [dict(SOIC_LAND, for_part="unclear")]) == ("self-checked", 1)
    assert land_drawn(monkeypatch, [dict(SOIC_LAND, generic=True)]) == ("self-checked", 1)


@lite
def test_what_the_look_cannot_settle_is_not_asked(monkeypatch):
    for k in ({"status": "disagreed"}, {"package_doubt": "another package"}, {"pins": "disagreed"},
              {"checks": [{"source": "x", "status": "disagreed"}]}):
        assert land_drawn(monkeypatch, [SOIC_LAND], **k)[1] == 0, k


@lite
def test_rows_of_unequal_length_need_their_pins_compared(monkeypatch):
    """4 pads on two sides and 6 on the others, read the other way round: the same copper turned, every number wrong."""
    a = [(i - 1.5) * .5 for i in range(4)]
    b = [(i - 2.5) * .5 for i in range(6)]
    pads = [pad(s * 1.4, y, .8, .3) for s in (-1, 1) for y in a] + [pad(x, s * 1.9, .3, .8) for s in (-1, 1) for x in b]
    spec = {"package_type": "qfn", "pin_count": 20}
    assert land_drawn(monkeypatch, [], pads=pads, spec=spec)[1] == 0
    assert land_drawn(monkeypatch, [], pads=pads, spec=spec, checks=[{"status": "agreed", "agreed": ["pin_positions"]}])[1] == 1
    assert land_drawn(monkeypatch, [], pads=qfn(), spec=dict(spec, pin_count=16))[1] == 1


def test_a_land_page_gives_a_named_footprint_the_pitch_and_thermal_pad_its_outline_leaves_out():
    land = dict(SOIC_LAND, dims=SOIC_LAND["dims"][:3] + [dim("centres", H, 5.0)])         # (other copper than the footprint's)
    read = lambda land, out: {"status": "read", "lands": [land], "outlines": [out]}
    no_pitch = without(SOIC_LEADS, 3)
    named = DC.verdict(soic(), read(land, no_pitch), named=True)
    assert (named["status"], named["land"]) == ("leads", "differs")
    assert DC.verdict(soic(), read(land, no_pitch))["status"] == "unproven"               # never for pads built from a read
    assert DC.verdict(soic(pitch=1.0), read(land, no_pitch), named=True)["status"] == "differs"
    for bad in (dict(land, for_part="unclear"), dict(land, generic=True), dict(land, unit="in"),
                dict(land, dims=land["dims"] + [dim("pitch", H, 2.54)])):                 # not surely this part's one pitch
        assert DC.verdict(soic(), read(bad, no_pitch), named=True)["leads"] == "unproven", bad
    ep = dict(land, pads_drawn=9, dims=land["dims"] + [dim("exposed_size", H, 2.0), dim("exposed_size", V, 3.0)])
    out = dict(SOIC_LEADS, pads_drawn=9)
    assert DC.verdict(soic(ep=(2, 3)), read(ep, out), named=True)["status"] == "leads"
    assert DC.verdict(soic(ep=(2, 3)), read(ep, out))["status"] == "differs"
    assert DC.verdict(soic(ep=(1, 1.5)), read(ep, out), named=True)["status"] == "differs"   # a thermal pad far too small
    assert DC.verdict(soic(ep=(2, 3)), read(dict(land, pads_drawn=9), out), named=True)["status"] == "differs"


def test_two_packages_both_called_this_parts_settle_nothing_for_a_read():
    """A sheet that draws an SOIC-8 and an MSOP-8, both answered "yes": whichever was read, one of them agrees (review of #488)."""
    small = dict(SOIC_LAND, dims=[dim("pad_size", H, 1.4), dim("pad_size", V, .42), dim("pitch", V, .65), dim("centres", H, 4.4)])
    built = soic(cx=2.2, w=1.4, h=.42, pitch=.65)
    v = DC.verdict(built, seen(lands=[SOIC_LAND, small]))
    assert v["status"] == "maker" and v["own"] is False
    assert DC.verdict(built, seen(lands=[small, small]))["own"] is True                 # the same land on two pages
    leads = dict(SOIC_LEADS, dims=[dim("lead_span", H, 9.0)] + SOIC_LEADS["dims"][1:])
    v = DC.verdict(soic(), seen(outlines=[SOIC_LEADS, leads]))
    assert v["status"] == "leads" and v["own"] is False
    assert DC.verdict(soic(), seen(outlines=[SOIC_LEADS]))["own"] is True


def test_a_drawing_of_holes_only_does_not_prove_any_ring():
    holes = {"pads_drawn": 2, "unit": "mm", "for_part": "yes", "page": 1, "dims": [dim("hole", None, 1.3), dim("centres", H, 5.0)]}
    two = lambda ring: [dict(pad(x, 0, ring, ring), hole=(1.3, 1.3)) for x in (-2.5, 2.5)]
    assert status(two(2.3), holes) == "agrees"
    assert status(two(4.6), holes) == "unproven" and status(two(1.35), holes) == "unproven"


def test_a_drawing_of_holes_only_has_no_pad_shape_to_doubt():
    """Oliver 2026-12-22: a hole with no pad size is sized and released. The look of a Wuerth hole pattern (691137710002) says no
    pads drawn and pad shape unclear, and that held the part (2026-12-23)."""
    look = {"pads_drawn": None, "pad_shape": "unclear", "generic": True, "unit": "mm", "for_part": "yes", "page": 1,
            "dims": [dim("hole", None, 1.3), dim("pitch", H, 5.0), dim("row_length", H, 5.0)]}
    two = lambda at=2.5, hole=1.3, ring=2.3: [dict(pad(x, 0, ring, ring), hole=(hole, hole)) for x in (-at, at)]
    assert status(two(), look) == "agrees"
    assert status(two(at=2.54), dict(look, dims=look["dims"][:1])) == "unproven"                  # (the places are not printed)
    assert status(two(at=2.0), look) == "differs" and status(two(hole=1.0, ring=2.0), look) == "differs"
    assert status(two(ring=4.6), look) == "unproven" and status(two(ring=1.35), look) == "unproven"
    for seen_copper in ({"pads_drawn": 2}, {"pad_shape": "other"}, {"dims": look["dims"] + [dim("pad_size", "both", 2.3)]}):
        assert status(two(), dict(look, **seen_copper)) == "unproven", seen_copper
    own = lambda pads, **new: DC.verdict(pads, {"status": "read", "lands": [dict(look, **new)], "outlines": []}).get("own")
    assert own(two())                                 # "pl = 5" at a pitch of 5 is two holes, however many the series' row shows
    assert not own(two(), for_part="unclear") and not own(two(), dims=look["dims"][:2] + [dim("row_length", H, None)])
    assert not own(two(), dims=look["dims"] + [dim("other", V, 4.05)])                            # (a second row, or a peg)
    assert not own(two(), pads_drawn=2, pad_shape="plain")
    assert not own(two(), dims=look["dims"][:2] + [dim("row_length", H, 10.0)])
    mixed = two() + [pad(0, 6, 2, 2)]                                                             # a pad that is not drilled
    assert status(mixed, dict(look, dims=look["dims"] + [dim("centres", V, 6.0)])) != "agrees"


@lite
def test_two_packages_or_a_drawing_found_by_web_search_do_not_free_a_read(monkeypatch):
    other = dict(SOIC_LAND, dims=[dim("pad_size", H, 1.4), dim("pad_size", V, .42), dim("pitch", V, .65), dim("centres", H, 4.4)])
    assert land_drawn(monkeypatch, [other, SOIC_LAND]) == ("self-checked", 1)
    web = [{"source": "second read", "status": "agreed", "same_pages": "web search (http://x)"}]
    assert land_drawn(monkeypatch, [SOIC_LAND], checks=web) == ("self-checked", 0)
    assert land_drawn(monkeypatch, [SOIC_LAND], prov={"outline": [{"code": "web search", "from": "x"}]}) == ("self-checked", 0)


@lite
def test_a_listed_pad_table_is_freed_only_with_its_numbers_seen(monkeypatch):
    from ecadlib import crosscheck as CC
    from tests.test_pad_numbers_1222 import land
    agreed = [{"source": "second read", "against": "second read (m)", "status": "agreed", "compared": ["pin_positions"],
               "agreed": ["pin_positions"], "disagreed": [], "not_compared": []}]
    pads = [soic()[i] for i in (0, 1, 2, 3, 7, 6, 5, 4)]                                 # land_drawn numbers them 1..8 in this order
    monkeypatch.setattr(CC, "pads_read", lambda spec: True)
    assert land_drawn(monkeypatch, [land()], pads=pads, checks=agreed) == ("agreed", 1) and land_drawn.st["pads_listed"]
    assert land_drawn(monkeypatch, [SOIC_LAND], pads=pads, checks=agreed) == ("self-checked", 1)      # no number is printed
    monkeypatch.setattr(CC, "pads_read", lambda spec: False)
    assert land_drawn(monkeypatch, [SOIC_LAND], pads=pads) == ("agreed", 1)
    assert land_drawn(monkeypatch, [land()], pads=soic()) == ("self-checked", 1)         # numbered across: 5 where 8 is printed


@lite
def test_your_assistants_look_is_no_independent_source(monkeypatch):
    from ecadlib import crosscheck as CC
    assert land_drawn(monkeypatch, [SOIC_LAND], via="assistant", mode="hold") == ("self-checked", 1)
    assert "agreeing_reads" not in land_drawn.record
    assert land_drawn(monkeypatch, [SOIC_LAND], via="assistant") == ("self-checked", 1)
    assert land_drawn.record["agreeing_reads"] == CC.AGREEING_READS                     # released, flagged as unseen by a person
    assert land_drawn(monkeypatch, [SOIC_LAND]) == ("agreed", 1) and "agreeing_reads" not in land_drawn.record


def test_another_land_that_says_nothing_or_an_outline_that_differs_is_no_agreement():
    """The same two packages of eight pads, the other one seen but hardly readable (second review of #488)."""
    small = dict(SOIC_LAND, dims=[dim("pad_size", H, 1.4), dim("pad_size", V, .42), dim("pitch", V, .65), dim("centres", H, 4.4)])
    built = soic(cx=2.2, w=1.4, h=.42, pitch=.65)
    empty, one = dict(SOIC_LAND, dims=[]), dict(SOIC_LAND, dims=[dim("pad_size", H, 1.4)])
    assert DC.verdict(built, seen(lands=[small]))["own"] is True
    for other in (empty, one):
        assert DC.verdict(built, seen(lands=[other, small]))["own"] is False, other
    assert DC.verdict(built, seen(lands=[small], outlines=[SOIC_LEADS]))["own"] is False    # one land, another package's leads
    assert DC.verdict(soic(), seen(lands=[SOIC_LAND], outlines=[SOIC_LEADS]))["own"] is True
    msop = dict(SOIC_LEADS, dims=[dim("lead_span", H, None, 4.7, 5.1), dim("lead_width", V, None, .22, .38),
                                  dim("lead_length", H, None, .4, .8), dim("lead_pitch", V, .65)])
    assert DC.verdict(built, seen(lands=[small], outlines=[msop]))["own"] is True
    for both in ([msop, SOIC_LEADS], [SOIC_LEADS, msop]):                               # one outline fits, the other does not
        assert DC.verdict(built, seen(lands=[small], outlines=both))["own"] is False
    blank = dict(SOIC_LEADS, dims=[])
    assert DC.verdict(built, seen(lands=[small], outlines=[msop, without(SOIC_LEADS, 0)]))["own"] is False   # hardly readable
    assert DC.verdict(built, seen(lands=[small], outlines=[blank]))["own"] is True      # (limit: alone, it settles nothing)


def test_leads_do_not_stand_in_for_a_printed_land_that_was_not_read():
    from ecadlib import kicad_land_check as KL
    hard = without(SOIC_LAND, 1)                                                         # its pad width was not sure
    for land in (hard, dict(SOIC_LAND, dims=[])):
        v = DC.verdict(soic(h=.7), seen(lands=[land], outlines=[SOIC_LEADS]))
        assert (v["status"], v["land"]) == ("leads", "unproven") and KL.judge_read(v)[0] == KL.HELD
        assert KL.judge(v, "SOIC-8")[0] == KL.FITS                                       # a KiCad footprint has its own record
    v = DC.verdict(soic(), seen(outlines=[SOIC_LEADS]))
    assert v["land"] is None and KL.judge_read(v)[0] == KL.FITS


def quad(l, w, c=3.0, pitch=1.27, n=4, m=None):
    a, b = [[(i - (k - 1) / 2) * pitch for i in range(k)] for k in (n, m or n)]
    return [pad(s * c, y, l, w) for s in (-1, 1) for y in a] + [pad(x, s * c, w, l) for s in (-1, 1) for x in b]


def quad_land(l, w, n=16, pitch=1.27, c=3.0):
    return {"pads_drawn": n, "unit": "mm", "for_part": "yes", "page": 1, "dims": [
        dim("pad_size", H, l), dim("pad_size", V, w), dim("pad_size", V, l), dim("pad_size", H, w), dim("pitch", V, pitch),
        dim("pitch", H, pitch), dim("centres", H, 2 * c), dim("centres", V, 2 * c)]}


def test_length_and_width_swapped_is_not_proved_by_a_land_that_fits_both():
    land = quad_land(1.0, .6)
    assert status(quad(.6, 1.0), land) == status(quad(1.0, .6), land) == "unproven"
    outer = dict(land, dims=land["dims"] + [dim("outer", H, 7.0), dim("outer", V, 7.0)])
    assert status(quad(1.0, .6), outer) == "agrees" and status(quad(.6, 1.0), outer) == "differs"
    fine = quad_land(.8, .25, pitch=.5)                                                  # swapped, its pads would touch
    assert status(quad(.8, .25, pitch=.5), fine) == "agrees" and status(quad(.25, .8, pitch=.5), fine) != "agrees"
    assert status(soic(), SOIC_LAND) == "agrees"


def test_uneven_rows_that_fit_only_turned_are_held_for_a_read():
    from ecadlib import kicad_land_check as KL
    drawn = quad(.8, .3, pitch=.5, n=6, m=4)
    land = quad_land(.8, .3, n=20, pitch=.5)
    land = dict(land, dims=land["dims"] + [dim("row_length", V, 2.5), dim("row_length", H, 1.5)])
    v = DC.verdict(drawn, seen(lands=[land]))
    assert v["status"] == "maker" and not v.get("turned") and KL.judge_read(v)[0] == KL.FITS
    v = DC.verdict(quad(.8, .3, pitch=.5, n=4, m=6), seen(lands=[land]))
    assert v["status"] == "maker" and v["turned"] is True and KL.judge_read(v)[0] == KL.HELD


def cut_look(text="R 1,8", value="1.8", sure=True, unit="mm", kind="other", shape="plain"):
    d = lambda kind, axis, value, text, sure=True: {"kind": kind, "axis": axis, "value": value, "min": "", "max": "", "text": text,
                                                    "sure": sure}
    land = {"page": 1, "title": "land pattern", "unit": unit, "for_part": "yes", "generic": False, "pads_drawn": 2,
            **({"pad_shape": shape} if shape else {}), "dims": [
        d("pad_size", H, "2.0", "2,0"), d("pad_size", V, "5.3", "5,3"), d("centres", H, "4.0", "4,0"), d(kind, None, value, text, sure)]}
    msg = {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps({"lands": [land], "outlines": []})}]}
    return dict(DR.parse(msg, [1]), status="read")


def test_pads_with_a_round_cut_out_are_not_plain_rectangles():
    """An inductor's two pads with R 1.8 cut out of their inner sides (review of #488): the size and the place are right,
    the copper is a quarter too much."""
    from ecadlib import kicad_land_check as KL
    two = [pad(x, 0, 2.0, 5.3) for x in (-2, 2)]
    for look in (cut_look(), cut_look(sure=False), cut_look(value=""), cut_look(text="2x R1.8", value=""), cut_look(sure=False, value="")):
        v = DC.verdict(two, look)
        assert v["status"] == "unproven" and "cut-out" in v["why"][0] and KL.judge_read(v)[0] == KL.HELD, look
    for look in (cut_look("(R0.05) TYP", "0.05"), cut_look("R1.0", "1.0"), cut_look("4 x 1.8 REF", "1.8")):
        assert DC.verdict(two, look)["status"] == "maker", look                          # rounded corners, round ends, no radius


def test_pads_the_look_does_not_call_plain_are_not_proved():
    """A cut-out printed any other way, or not at all, is still seen in the picture (stress test of #488: 27 of 34 passed)."""
    from ecadlib import kicad_land_check as KL
    two, plain = [pad(x, 0, 2.0, 5.3) for x in (-2, 2)], ("0,8 x 45", "0.8")
    assert DC.verdict(two, cut_look(*plain))["status"] == "maker"
    for shape in ("other", "unclear", None, "no such word"):                             # None: an answer from before the question
        v = DC.verdict(two, cut_look(*plain, shape=shape))
        assert v["status"] == "unproven" and v["land"] == "unproven" and KL.judge_read(v)[0] == KL.HELD, shape
    wrong = [pad(x, 0, 2.6, 5.3) for x in (-2, 2)]
    assert DC.verdict(wrong, cut_look(*plain, shape="other"))["land"] == "differs"       # a wrong size is still said
    assert "pad_shape" in DR.schema()["properties"]["lands"]["items"]["required"]
    assert "pad_shape" not in DR.schema()["properties"]["outlines"]["items"]["properties"]


def test_a_built_pad_of_an_odd_shape_is_not_proved_by_its_box():
    """An L-shaped pad fills the same box as the maker's plain one (review of the pad shape question)."""
    land = {"pads_drawn": 2, "unit": "mm", "for_part": "yes", "page": 1, "pad_shape": "plain", "dims": [
        dim("pad_size", H, 2.0), dim("pad_size", V, 5.3), dim("centres", H, 4.0)]}
    two = lambda body: "(footprint \"x\" (layer \"F.Cu\") " + " ".join(body.format(n=n, x=x) for n, x in ((1, -2), (2, 2))) + ")"
    smd = '(pad "{n}" smd %s (at {x} 0%s) (size %s) (layers "F.Cu")%s)'
    poly = (' (options (clearance outline) (anchor rect)) (primitives (gr_poly (pts (xy -1 -2.65) (xy 1 -2.65) (xy 1 -2) '
            '(xy -0.3 -2) (xy -0.3 2.65) (xy -1 2.65)) (width 0) (fill yes)))')
    chamfer = " (roundrect_rratio %s) (chamfer_ratio 0.5) (chamfer top_left bottom_left)"
    ok = [smd % ("rect", "", "2 5.3", ""), smd % ("oval", "", "2 5.3", ""), smd % ("rect", " 90", "5.3 2", ""),
          smd % ("roundrect", "", "2 5.3", " (roundrect_rratio 0.25)"),
          smd % ("roundrect", "", "2 5.3", " (roundrect_rratio 0.25) (chamfer_ratio 0)"),
          '(pad "{n}" smd rect (at {x} -1.325) (size 2 2.65) (layers "F.Cu")) (pad "{n}" smd rect (at {x} 1.325) (size 2 2.65) (layers "F.Cu"))']
    odd = [smd % ("custom", "", "0.5 0.5", poly), smd % ("trapezoid", "", "2 5.3", " (rect_delta 2 0)"),
           smd % ("roundrect", "", "2 5.3", chamfer % 0), smd % ("roundrect", "", "2 5.3", chamfer % 0.25),
           '(pad "{n}" smd rect (at {x} -2.325) (size 2 0.65) (layers "F.Cu")) (pad "{n}" smd rect (at {x} 0) (size 0.7 5.3) (layers "F.Cu"))']
    for body, want in [(b, "agrees") for b in ok] + [(b, "unproven") for b in odd]:
        pads = DC.pads_of(two(body))
        assert len(pads) == 2 and max(abs(p["s"][0] - 2.0) + abs(p["s"][1] - 5.3) for p in pads) < .01, body
        assert status(pads, land) == want, body
    lps = '(footprint "x" (pad "1" smd custom (at -1.4749999999999999 0) (size 1 1) (layers "F.Cu")' + poly + "))"
    assert DC._odd_pads(lps) and DC.pads_of(lps)[0]["odd"]                               # (found again where rounding splits it)


def _qfn(ep=(3.7,), pieces=1, pads=16, away=0.0):
    """A .kicad_mod with four rows of four pads round a thermal pad: one solid square, or 3 x 3 squares with vias in the gaps."""
    pad = lambda n, x, y, w, h: f'(pad "{n}" smd rect (at {x:g} {y:g}) (size {w:g} {h:g}) (layers "F.Cu" "F.Mask"))'
    out = []
    for i in range(4):
        a = -.975 + .65 * i
        out += [pad(1 + i, -3.5, a, 1, .3), pad(5 + i, a, 3.5, .3, 1), pad(9 + i, 3.5, -a, 1, .3), pad(13 + i, -a, -3.5, .3, 1)]
    if pieces == 1:
        out.append(pad(17, 0, 0, 3.7, 3.7))
    else:
        out += [pad(17, x + away, y, .9, .9) for x in (-1.4, 0, 1.4) for y in (-1.4, 0, 1.4)]
        out += [f'(pad "17" thru_hole circle (at {x} 0) (size 0.6 0.6) (drill 0.2) (layers "*.Cu"))' for x in (-.7, .7)]
    return "(footprint x (attr smd) " + " ".join(out) + ")"


def _qfn_seen(pieces, n=17, **k):
    land = dict({"pads_drawn": n, "unit": "mm", "for_part": "yes", "page": 5, "pad_shape": "plain", "thermal_pieces": pieces, "dims": [
        dim("pad_size", H, 1), dim("pad_size", V, .3), dim("pitch", V, .65), dim("pitch", H, .65), dim("centres", H, 7),
        dim("centres", V, 7), dim("pad_size", H, .3), dim("pad_size", V, 1), dim("exposed_size", H, 3.7), dim("exposed_size", V, 3.7)]}, **k)
    out = {"pads_drawn": 17, "unit": "mm", "for_part": "yes", "page": 4, "dims": [
        dim("lead_span", None, 7.4, 7.3, 7.5), dim("body", None, 7.4, 7.3, 7.5), dim("lead_width", None, .25, .2, .3),
        dim("lead_length", None, .6, .5, .7), dim("lead_pitch", None, .65), dim("exposed_size", None, 3.7)]}
    return seen(lands=[land], outlines=[out])


def test_a_thermal_pad_the_maker_draws_in_pieces_is_not_one_solid_pad():
    """ESP32-S3-WROOM-1, 2026-12-23: Espressif prints nine squares of 0.9 mm with the vias between them, KiCad has one solid
    pad; it went out with a warning, the pad counted as one in both."""
    one, nine = DC.pads_of(_qfn()), DC.pads_of(_qfn(pieces=9))
    assert len(one) == len(nine) == 17 and [p["pieces"] for p in nine if p["ep"]] == [9]
    v = DC.verdict(one, _qfn_seen(1), named=True)
    assert v["status"] == "maker", v
    for n in (17, 25):                                # (the squares counted as one pad, or each by itself)
        v = DC.verdict(one, _qfn_seen(9, n), named=True)
        assert v["status"] == "differs" and KL.judge(v, "x")[0] == KL.HELD, v
        assert KL.judge_read(DC.verdict(one, _qfn_seen(9, n)))[0] == KL.HELD
        v = DC.verdict(nine, _qfn_seen(9, n), named=True)
        assert v["status"] == "leads" and KL.judge(v, "x")[0] == KL.FITS, v       # the squares' own size is not compared
    v = DC.verdict(nine, _qfn_seen(1), named=True)
    assert v["status"] == "differs" and "9 separate pieces" in v["why"][0], v
    v = DC.verdict(one, _qfn_seen(None))              # could not be told: no proof for pads built from a read
    assert v["land"] == "unproven" and KL.judge_read(v)[0] == KL.HELD, v
    assert KL.judge(DC.verdict(one, _qfn_seen(None), named=True), "x")[0] == KL.FITS
    assert max(p["pieces"] for p in DC.pads_of(_qfn(pieces=9, away=6))) == 1                          # not inside the other pads: no thermal pad


def test_the_look_is_asked_how_many_pieces():
    land = DR.schema()["properties"]["lands"]["items"]
    assert "thermal_pieces" in land["required"] and "thermal_pieces" not in DR.schema()["properties"]["outlines"]["items"]["properties"]
    a = answer()
    for said, want in ((9, 9), (0, None), ("9", None), (True, None)):
        a["lands"][0]["thermal_pieces"] = said
        assert DR.parse(message(a), [29, 30])["lands"][0]["thermal_pieces"] == want
    assert DC.verdict(soic(), dict(DR.parse(message(a), [29, 30]), status="read"))["status"] == "maker"     # no thermal pad: no question


def test_what_is_kept_though_the_maker_prints_another_land_says_by_how_much():
    land = _qfn_seen(1)
    land["lands"][0]["dims"][1] = dim("pad_size", V, .35)
    what, said = KL.judge(DC.verdict(DC.pads_of(_qfn()), land, named=True), "QFN-16")
    assert what == KL.FITS and "KiCad's pads were kept though they are up to 0.05 mm from the maker's printed land" in said, said
    assert "the standard pads were kept" in KL.judge(DC.verdict(DC.pads_of(_qfn()), land, named=True), "SOIC-8", "standard:X:SOIC-8")[1]


def _rows(xs, size, n, pitch, extra=()):
    return [{"num": "", "c": (sg * xs, (i - (n - 1) / 2) * pitch), "s": size, "hole": (0, 0), "ep": False, "odd": False}
            for sg in (-1, 1) for i in range(n)] + list(extra)


def test_terminals_under_a_body_may_have_a_long_pad_and_a_wide_tolerance():
    """u-blox MAX-M10S, Johanson 0900FM15K0039 and Decawave DWM1000, 2026-12-23: good KiCad pads were held."""
    edge = lambda body, w, foot, n, **k: dict({"pads_drawn": n, "unit": "mm", "for_part": "yes", "page": 1, "dims": [
        *([dim("body", H, body)] if body else []), dim("lead_span", H, 9.7, 9.6, 9.8), dim("lead_width", V, *w),
        dim("lead_length", H, foot), dim("lead_pitch", V, 1.1)]}, **k)
    pads = _rows(4.75, (1.8, .7), 9, 1.1)
    said = lambda d, p=pads: DC.check_leads(p, d)
    assert said(edge(9.7, (.75, .6, .9), 1.0, 18))["status"] == "agrees"
    for d in (edge(8.0, (.7, .6, .8), 1.0, 18), edge(None, (.7, .6, .8), 1.0, 18)):    # leads that reach out of the body: as before
        assert "past the lead" in str(said(d)["why"]), said(d)
    assert "0.9 mm wide" in str(said(edge(8.0, (.75, .6, .9), 1.0, 18))["why"])
    assert "mm wide" in str(said(edge(9.7, (.9, .8, 1.0), 1.0, 18))["why"])            # wider than the pad in the middle too
    assert "past the lead" in str(said(edge(9.7, (.7, .6, .8), .5, 18))["why"])        # a short terminal: no such pad
    far = _rows(4.85, (2.6, .7), 9, 1.1)                                               # 1.3 mm past the edge: only where the
    land = {"pads_drawn": 18, "unit": "mm", "for_part": "yes", "page": 2, "pad_shape": "other", "dims": [dim("pad_size", H, 2.6)]}
    d = edge(9.7, (.7, .6, .8), 1.3, 18)                                               # maker prints that length
    assert DC.verdict(far, seen(outlines=[d]), named=True)["leads"] == "differs"
    assert DC.verdict(far, seen(lands=[land], outlines=[d]), named=True)["leads"] == "agrees"


def test_pads_on_three_sides_have_no_opposite_row():
    end = [{"num": "", "c": (x, 5.6), "s": (.8, 1.8), "hole": (0, 0), "ep": False, "odd": False} for x in (-1.1, 0, 1.1)]
    d = {"pads_drawn": 21, "unit": "mm", "for_part": "yes", "page": 1, "dims": [
        dim("lead_span", H, 9.7), dim("body", H, 9.7), dim("lead_span", V, 20), dim("lead_width", None, .7), dim("lead_length", None, 1.0),
        dim("lead_pitch", None, 1.1)]}
    got = DC.check_leads(_rows(4.75, (1.8, .8), 9, 1.1, end), d)
    assert got["status"] == "unproven" and "two opposite rows of pads" in got["why"], got


@lite
def test_numbers_that_fix_too_little_are_said_in_words():
    """DWM1000 (chips test 2026-12-23): the note listed "along pad place -6.3; along pad place 6.3; ..." and read like a comparison."""
    pads = [{"num": str(i + 1), "c": (x, y), "s": (1.0, 0.5), "hole": (0.0, 0.0), "ep": False} for i, (x, y) in
            enumerate([(-2, -1), (-2, 1), (2, 1), (2, -1)])]
    v = DC.check(pads, {"pads_drawn": 4, "dims": [{"kind": "pad_size", "axis": "horizontal", "value": 1.0}]})
    assert v["status"] == "unproven" and len(v["why"]) == 1 and v["why"][0].startswith("the numbers read from the drawing leave "), v
    assert v["why"][0].endswith(", ...)"), v


if __name__ == "__main__":
    import sys
    from tests import run_all
    sys.exit(run_all.main(["test_drawing_check_1222"]))


def test_two_leads_on_a_side_and_a_pitch_printed_as_a_range():
    """Richtek's SOT-23-5 prints e = 0.838 to 1.041 only: the side with two leads stands two pitches apart (RT9013-33GB)."""
    pads = [pad(-1.14, y, 1.32, .6) for y in (-.95, 0, .95)] + [pad(1.14, y, 1.32, .6) for y in (-.95, .95)]
    leads = lambda lo, hi: {"pads_drawn": 5, "unit": "mm", "for_part": "yes", "page": 11, "dims": [
        dim("lead_span", "horizontal", None, 2.591, 2.997), dim("lead_pitch", "vertical", None, lo, hi),
        dim("lead_width", "vertical", None, .356, .559), dim("lead_length", "horizontal", None, .3, .61)]}
    assert status(pads, leads(.838, 1.041), DC.check_leads) == "agrees"
    for lo, hi in ((.6, .7), (1.2, 1.35), (.45, .55), (1.85, 1.95)):
        assert status(pads, leads(lo, hi), DC.check_leads) == "differs", (lo, hi)
    pair = [pad(x, y, 1.32, .6) for x in (-1.14, 1.14) for y in (-.95, .95)]
    assert status(pair, dict(leads(1.85, 1.95), pads_drawn=4), DC.check_leads) == "agrees"


# KiCad's own lands, outlines as TI and Nexperia print them
def tab_land(leads, cx, w, h, tab, tab_c):
    return [pad(-cx, y, w, h, str(i + 1)) for i, y in enumerate(leads)] + [pad(tab_c, 0, *tab, "9", True)]


SOT223 = tab_land((-2.3, 0, 2.3), 3.15, 2.0, 1.5, (2.0, 3.8), 3.15)
LFPAK = tab_land((-1.905, -.635, .635, 1.905), 2.83, 1.15, .7, (4.62, 4.7), 1.1)


def tab_drawing(n, span, pitch, width, foot, tab, wide="exposed_size"):
    return {"pads_drawn": n, "unit": "mm", "for_part": "yes", "page": 22, "dims": [
        dim("lead_span", "horizontal", None, *span), dim("lead_pitch", "vertical", pitch), dim("lead_width", "vertical", None, *width),
        dim("lead_length", "horizontal", None, *foot)] + ([dim(wide, "vertical", None, *tab)] if tab else [])}


SOT223_OUT = dict(n=4, span=(6.7, 7.3), pitch=2.3, width=(.66, .84), foot=(.75, 1.1), tab=(2.9, 3.1))
LFPAK_OUT = dict(n=5, span=(5.8, 6.2), pitch=1.27, width=(.35, .5), foot=(.4, .85), tab=(3.62, 4.41))


def test_a_tab_opposite_one_row_of_leads():
    """SOT-223 and LFPAK56 (TLV1117LV33DCYR, BUK9Y4R4-40E): the big pad is a lead's end on its side, not a pad in the middle."""
    for land, out in ((SOT223, SOT223_OUT), (LFPAK, LFPAK_OUT)):
        for pads in (land, turned(land)):
            assert status(pads, tab_drawing(**out), DC.check_leads) == "agrees", out
            assert status(pads, tab_drawing(wide="lead_width", **out), DC.check_leads) == "agrees", out
        assert status(land, tab_drawing(**dict(out, tab=None)), DC.check_leads) != "agrees"      # the tab's width is not printed
        lo, hi = out["span"]
        for wrong in (dict(span=(lo + 2.2, hi + 2.2)), dict(span=(lo - 2.2, hi - 2.2)), dict(pitch=out["pitch"] * .8),
                      dict(pitch=out["pitch"] * 1.2), dict(tab=(out["tab"][0] + 2, out["tab"][1] + 2)), dict(tab=(.9, 1.1)),
                      dict(width=(1.9, 2.1)), dict(n=out["n"] - 1), dict(n=out["n"] + 1)):
            assert status(land, tab_drawing(**dict(out, **wrong)), DC.check_leads) == "differs", (out["n"], wrong)


def test_a_tab_drawn_too_near_the_leads_or_two_rows_and_no_tab():
    near = LFPAK[:-1] + [pad(.25, 0, 6.32, 4.7, "9", True)]                      # it runs under the leads' feet
    assert status(near, tab_drawing(**LFPAK_OUT), DC.check_leads) == "differs"
    middle = SOT223[:-1] + [pad(0, 0, 2.0, 3.8, "9", True)]                      # a pad in the middle and no lead on the far side
    assert status(middle, tab_drawing(**SOT223_OUT), DC.check_leads) != "agrees"
    assert status(soic(), tab_drawing(**dict(SOT223_OUT, n=8)), DC.check_leads) != "agrees"


def test_a_tabs_length_is_not_compared_so_it_proves_no_read():
    seen_ = {"status": "read", "lands": [], "outlines": [tab_drawing(**SOT223_OUT)]}
    assert DC.verdict(SOT223, seen_, named=True)["own"] is True
    v = DC.verdict(SOT223, seen_)
    assert (v["status"], v["own"]) == ("leads", False)


def test_a_locating_hole_is_no_pad_and_its_place_was_not_compared():
    """Panasonic's EVQPUL: four pads and two bare 0.75 mm holes for the switch's pegs. "The footprint has 6" was no difference."""
    smd = '(pad "%s" smd rect (at %g %g) (size 1.55 1) (layers "F.Cu"))'
    peg = '(pad "" np_thru_hole circle (at 0 %g) (size .75 .75) (drill .75) (layers "*.Cu" "*.Mask"))'
    text = "(footprint x " + " ".join([smd % (n, x, y) for n, x, y in ((3, -2.625, -.85), (4, -2.625, .85), (1, 2.625, -.85), (2, 2.625, .85))]
                                      + [peg % y for y in (-1.375, 1.375)]) + ")"
    land = {"pads_drawn": 4, "unit": "mm", "for_part": "yes", "page": 1, "pad_shape": "plain", "generic": False, "dims": [
        dim("outer", H, 6.8), dim("inner", H, 3.7), dim("gap", V, .7), dim("outer", V, 2.7), dim("hole", "both", .75)]}
    pads = DC.pads_of(text)
    assert len(pads) == 4 and DC.pegs(text) == 2
    assert DC.check(pads, DC.in_mm(dict(land, dims=land["dims"][:4])))["status"] == "agrees"
    ring = text.replace('(pad "" np_thru_hole circle (at 0 -1.375) (size .75 .75)', '(pad "" thru_hole circle (at 0 -1.375) (size 1.2 1.2)')
    assert len(DC.pads_of(ring)) == 5 and DC.pegs(ring) == 1          # copper round it: a pad like any other
    from ecadlib import kicad_land_check as KL
    look = {"status": "read", "lands": [dict(land, dims=land["dims"][:4])], "outlines": []}
    v = DC.verdict(pads, look, bare=DC.pegs(text))
    what, why = KL.judge_read(v)
    assert v["status"] == "maker" and what == KL.HELD and "2 locating holes" in why
    assert KL.judge_read(dict(v, pegs=0))[0] == KL.FITS
    assert KL.judge(DC.verdict(pads, look, named=True, bare=2), "SW_x")[0] == KL.FITS


def test_a_smaller_package_whose_pitch_is_printed_as_a_wide_range():
    """SC-70-5 and SC-70-6 with a pitch of "0.55 to 0.75" on the SOT-23 lands (0.95): half of each outer lead was off its pad."""
    for right in ((-.95, .95), (-.95, 0, .95)):
        land = [pad(-1.14, y, 1.32, .6) for y in (-.95, 0, .95)] + [pad(1.14, y, 1.32, .6) for y in right]
        def leads(lo, hi, value=None):
            return {"pads_drawn": len(land), "unit": "mm", "for_part": "yes", "page": 11, "dims": [
                dim("lead_span", H, None, 2.2, 2.6), dim("lead_pitch", V, value, lo, hi),
                dim("lead_width", V, None, .15, .3), dim("lead_length", H, None, .26, .46)]}
        for lo, hi in ((.55, .75), (.6, .7), (.5, .85)):
            assert status(land, leads(lo, hi), DC.check_leads) == "differs", (len(land), lo, hi)
        for lo, hi in ((.838, 1.041), (.9, 1.0), (.95, 1.05), (.85, .93)):
            assert status(land, leads(lo, hi), DC.check_leads) == "agrees", (len(land), lo, hi)
        assert status(land, leads(.9, 1.0, .95), DC.check_leads) == "agrees"


def test_a_tab_slid_along_its_leads_is_not_proved():
    for land, out in ((SOT223, SOT223_OUT), (LFPAK, LFPAK_OUT)):
        slid = land[:-1] + [dict(land[-1], c=(land[-1]["c"][0], .5))]
        assert status(land, tab_drawing(**out), DC.check_leads) == "agrees"
        assert status(slid, tab_drawing(**out), DC.check_leads) != "agrees"
