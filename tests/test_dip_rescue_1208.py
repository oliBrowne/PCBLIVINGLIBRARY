"""A plain DIP whose datasheet draws it nowhere gets KiCad's DIP land (110-part benchmark 2026-12-08, 16550: TI's
PC16550D sheet prints "PDIP (40) 52.58 mm x 13.97 mm" in its device table and draws only the PLCC). The land is fixed
by the pin count and the row spacing; the rows come from the body the PDF prints for the package, never from a bare
"DIP-40" (KiCad has DIP-40_W15.24mm and DIP-40_W25.4mm)."""
from ecadlib import crosscheck as CC, librarian as L, stdparts as SP
from tests.fixtures_lite import lite
from ecadlib import footprint_bench as FB
from ecadlib.eval import runner as R, score as S

PINS40 = [str(i) for i in range(1, 41)]
NO_DRAWING = {"name": "DIP-40", "package_type": "custom", "pin_count": 40, "pad_table": None, "land": None,
              "pin_positions": None, "unresolved": ["body_length", "body_width", "pitch", "pad_table"]}
TI_TABLE = "PART NUMBER PACKAGE BODY SIZE (NOM)\nPDIP (40) 52.58 mm x 13.97 mm\n"


def test_kicads_plain_dip_lands_are_built_as_kicad_draws_them():
    data = R.load_set("kicad-v1")
    for name in ("DIP-40_W15.24mm", "DIP-28_W15.24mm", "DIP-16_W7.62mm", "DIP-8_W7.62mm", "DIP-4_W7.62mm"):
        res = S.score(FB.numbers(SP.build(name)[0]), data["references"][f"Package_DIP:{name}"])
        assert res["pass"], (name, res["errors"])
        assert SP.kicad_ref(name) == f"Package_DIP:{name}"


def test_only_kicads_300_and_600_mil_dips_and_never_in_the_table_identify_searches():
    assert SP.dip_entry("DIP-40_W25.4mm") is None and SP.dip_entry("DIP-7_W7.62mm") is None
    assert SP.dip_entry("DIP-2_W7.62mm") is None and SP.dip_entry("DIP-40_W15.24mm_LongPads") is None
    # the standard table holds KiCad's plain DIP lands under their full names (the rows given: a BOM's KiCad name, a
    # part search's case '16-DIP (0.300", 7.62mm)'), but identify never searches them (review 2026-12-09, F1): a read's
    # sizes or a bare "DIP-40" (KiCad has DIP-40_W15.24mm and DIP-40_W25.4mm) name no DIP land
    assert not any("DIP" in n.upper() for _, n in SP._generic())
    mm = lambda v: {"min": v, "nom": v, "max": v}
    dip8 = dict(pin_count=8, pitch=mm(2.54), body_length=mm(9.27), body_width=mm(6.35), lead_span=mm(7.62))
    for kind in ("tht", "dip", "custom", "gullwing", None):
        for name in ("DIP-8_W7.62mm", "PDIP-8", "DIP-8", None):
            got = SP.identify(dict(dip8, package_type=kind, name=name))[0]
            assert not str(got or "").upper().startswith(("DIP", "PDIP")), (kind, name, got)
    got = SP.identify(dict(NO_DRAWING, body_width=mm(13.97), body_length=mm(52.58), pitch=mm(2.54)))[0]
    assert not str(got or "").upper().startswith("DIP"), got
    for text in ("DIP-40", "PDIP-8", "DIP8", "8-DIP", "40-DIP", "CDIP-20", "DIP-40 (600 mil)", "DIP-8 300mil",
                 "DIP-8_W7.62mm_LongPads", "DIP-40_W25.4mm"):
        assert SP.footprint_for([text])[0] is None, text
    assert SP.footprint_for(["Package_DIP:DIP-8_W7.62mm"])[0] == "DIP-8_W7.62mm"    # KiCad's own name gives the rows


def test_the_16550_read_gets_the_600_mil_land():
    name, how = SP.dip_rescue(NO_DRAWING, "DIP-40", PINS40, [[13.97, 52.58]])
    assert name == "DIP-40_W15.24mm", how
    assert SP.dip_rescue(dict(NO_DRAWING, pin_count=8, name="PDIP-8"), "PDIP-8", PINS40[:8], [[6.35, 9.81]])[0] == \
        "DIP-8_W7.62mm"


def test_no_rescue_when_anything_is_off():
    rescue = lambda **kw: SP.dip_rescue(kw.get("read", NO_DRAWING), kw.get("package", "DIP-40"), kw.get("pins", PINS40),
                                        kw.get("bodies", [[13.97, 52.58]]))[0]
    assert rescue() == "DIP-40_W15.24mm"
    assert rescue(read=dict(NO_DRAWING, pad_table={"pads": []})) is None       # the read's drawing decides
    assert rescue(read=dict(NO_DRAWING, pin_positions=[{"number": "1"}])) is None
    assert rescue(read=dict(NO_DRAWING, pin_count=42)) is None
    assert rescue(package="SOIC-40") is None and rescue(package="SDIP-40") is None and rescue(package="DIP") is None
    assert rescue(pins=PINS40[:-1]) is None and rescue(pins=PINS40[:-1] + ["NC"]) is None
    assert rescue(bodies=[]) is None and rescue(bodies=[[13.97, 52.58], [17.53, 17.53]]) is None   # one body only
    assert rescue(bodies=[[10.16, 52.58]]) is None                              # 400 mil: no rows inferred
    assert rescue(bodies=[[13.97, 37.0]]) is None                               # a shrink DIP's 1.778 mm pitch
    assert rescue(bodies=[[13.97, 60.0]]) is None
    pins42, dip42 = [str(i) for i in range(1, 43)], dict(NO_DRAWING, pin_count=42, name="DIP-42")
    assert rescue(package="DIP-42", read=dip42, pins=pins42, bodies=[[13.97, 37.0]]) is None   # a shrink DIP-42
    assert rescue(package="DIP-42", read=dip42, pins=pins42, bodies=[[13.97, 54.0]]) == "DIP-42_W15.24mm"   # 2.54 mm


class _Reader:
    def __init__(self, text):
        self.text = text

    def _page_texts(self, data, digest):
        return [self.text]


def _lib(text):
    cls = next(v for v in vars(L).values() if isinstance(v, type) and hasattr(v, "dip_land"))
    lib = cls.__new__(cls)
    lib.reader = _Reader(text)
    return lib


def test_the_librarian_takes_the_rows_from_the_body_the_pdf_prints():
    res = {"spec": NO_DRAWING, "symbol": {"pins": [{"num": n, "name": f"P{n}"} for n in PINS40]}}
    job = {"data": b"%PDF", "src_hash": "x", "part": "16550", "package": "DIP-40"}
    name, how, why = _lib(TI_TABLE).dip_land(res, job)
    assert name == "DIP-40_W15.24mm" and "13.97" in how and "draws no outline" in why
    assert _lib("PDIP (40) 52.58 mm x 25.0 mm\n").dip_land(res, job) is None    # 1000 mil: nothing inferred
    assert _lib("no package here\n").dip_land(res, job) is None
    assert _lib(TI_TABLE).dip_land(res, dict(job, data=None)) is None


@lite
def test_a_rescued_dip_still_gets_its_second_read(tmp_path):
    # held_anyway skips the second read only when nothing can stand in for the held read: KiCad's DIP land can,
    # so the pin names are still read twice (a real output folder: no fp-edit saved, so only the rescue decides)
    res = {"spec": NO_DRAWING, "symbol": {"pins": [{"num": n, "name": f"P{n}"} for n in PINS40]},
           "needs_review": ["schema: (root): 'pad_table' is a required property"], "sidecar": {}}
    job = {"data": b"%PDF", "src_hash": "x", "part": "16550", "name": "U1", "package": "DIP-40", "fp_needed": True}

    class Rd(_Reader):
        out = tmp_path
    body = dict(res, spec=dict(NO_DRAWING, body_width={"nom": 13.97}))      # a body a second read can confirm
    assert CC.held_anyway(Rd(TI_TABLE), job, body) is None
    assert CC.held_anyway(Rd("no body size printed\n"), job, body)             # nothing stands in: held, no 2nd read
    assert CC.held_anyway(Rd(TI_TABLE), dict(job, package="SOIC-40"), body)
    assert CC.held_anyway(Rd(TI_TABLE), dict(job, search_description="40-SMD gull wing"), body)


def test_a_read_that_says_more_than_dip_n_is_not_rescued():
    # review 2026-12-08: the rescue must not stand in for a read that found another lead form, pitch or body
    rescue = lambda read, bodies=([6.4, 9.65],), package="DIP-8", pins=PINS40[:8]: \
        SP.dip_rescue(read, package, pins, list(bodies))[0]
    dip8 = dict(NO_DRAWING, name="DIP-8", pin_count=8)
    assert rescue(dip8) == "DIP-8_W7.62mm"
    assert rescue(dict(dip8, name="")) == "DIP-8_W7.62mm"                     # no name of its own: the BOM's
    gull = dict(dip8, name="DIP-8 SMD", package_type="gullwing", pitch=2.54,
                lead_span={"min": 9.9, "nom": 10.16, "max": 10.4}, terminal_length={"min": 0.8, "nom": 1.0, "max": 1.2})
    assert rescue(gull) is None                                                # a gull-wing read
    assert rescue(dict(dip8, package_type="gullwing")) is None
    assert rescue(dict(dip8, name="DIP-8 SMD")) is None and rescue(dict(dip8, name="8-DIP Gull Wing")) is None
    assert rescue(dict(dip8, name="SOIC-8")) is None and rescue(dict(dip8, name="DIP-16")) is None
    assert rescue(dict(dip8, description="8-pin DIP, gull-wing lead form option")) is None
    assert rescue(dict(dip8, drawing="SMD DIP-8 (gull wing)")) is None
    assert rescue(dict(dip8, pitch=1.778)) is None                             # a shrink DIP's pitch
    assert rescue(dict(dip8, pitch={"nom": 2.54})) == "DIP-8_W7.62mm"          # its own pitch agrees
    assert rescue(dict(dip8, lead_span={"nom": 7.62})) is None                 # lead geometry read: it decides
    assert rescue(dict(dip8, terminal_width={"min": 0.36, "max": 0.56})) is None
    assert rescue(dict(dip8, drill=0.8)) is None
    # the read's own body must fit the same rows as the printed one
    pins28 = [str(i) for i in range(1, 29)]
    dip28 = dict(NO_DRAWING, name="PDIP-28", pin_count=28)
    assert rescue(dip28, [[7.0, 35.2]], "DIP-28", pins28) == "DIP-28_W7.62mm"
    assert rescue(dict(dip28, body_width={"nom": 13.97}, body_length={"nom": 36.8}), [[7.0, 35.2]], "DIP-28",
                  pins28) is None                                              # read 600 mil, printed 300 mil
    assert rescue(dict(dip28, body_width={"nom": 7.0}, body_length={"nom": 35.2}), [[7.0, 35.2]], "DIP-28",
                  pins28) == "DIP-28_W7.62mm"
    assert rescue(dict(dip28, body_width={"min": 6.1, "max": 7.11}), [[7.0, 35.2]], "DIP-28", pins28) == \
        "DIP-28_W7.62mm"
    assert rescue(dict(dip28, body_length={"nom": 26.0}), [[7.0, 35.2]], "DIP-28", pins28) is None   # 1.778 mm pitch
    assert rescue(dict(dip28, body_width="7 mm"), [[7.0, 35.2]], "DIP-28", pins28) is None   # unreadable: no rescue


def test_a_part_search_that_says_another_lead_form_stops_the_rescue():
    res = {"spec": NO_DRAWING, "symbol": {"pins": [{"num": n, "name": f"P{n}"} for n in PINS40]}}
    job = {"data": b"%PDF", "src_hash": "x", "part": "16550", "package": "DIP-40"}
    assert _lib(TI_TABLE).dip_land(res, dict(job, search_description="IC UART 40-DIP"))[0] == "DIP-40_W15.24mm"
    for said in ("High Speed Optocoupler, 8-DIP Gull Wing", "IC UART 40-SMD", "IC UART 40SMDIP",
                 "UART, surface mount", "40-SDIP shrink"):
        assert _lib(TI_TABLE).dip_land(res, dict(job, search_description=said)) is None, said
    assert _lib(TI_TABLE).dip_land(res, dict(job, search_package="DIP-40_W15.24mm"))[0] == "DIP-40_W15.24mm"
    assert _lib(TI_TABLE).dip_land(res, dict(job, search_package="DIP-40_W25.4mm")) is None   # the listing's rows
    assert _lib(TI_TABLE).dip_land(res, dict(job, search_package="PLCC-44")) is None


def test_the_rescue_is_off_when_standard_lands_are():
    res = {"spec": NO_DRAWING, "symbol": {"pins": [{"num": n, "name": f"P{n}"} for n in PINS40]}}
    job = {"data": b"%PDF", "src_hash": "x", "part": "16550", "package": "DIP-40"}
    lib = _lib(TI_TABLE)
    lib.rules = {"datasheet": {"standard_land": "off"}}
    assert lib.dip_land(res, job) is None


def test_more_words_and_counts_that_stop_the_rescue():
    rescue = lambda read=NO_DRAWING, package="DIP-40", pins=PINS40, bodies=([13.97, 52.58],), said=(): \
        SP.dip_rescue(read, package, pins, list(bodies), said)[0]
    assert rescue() == "DIP-40_W15.24mm"
    for said in ("IC OPAMP GP 2 CIRCUIT 8VSSOP", "IC UART 40-PLCC", "IC 44QFN", "8-MSOP", "IC 40SO"):
        assert rescue(said=(said,)) is None, said
    assert rescue(said=("IC UART FIFO 40DIP", "so it goes")) == "DIP-40_W15.24mm"   # "so" is no package
    for words in ("400 mil row spacing", "rows 10.16 mm apart", "0.400\" wide", "bridge rectifier"):
        assert rescue(read=dict(NO_DRAWING, description=words)) is None, words
    assert rescue(read=dict(NO_DRAWING, source={"drawing": "SOIC-40 gull wing"})) is None
    dip6 = dict(NO_DRAWING, name="DIP-6", pin_count=6)                         # under 8 pins: optocouplers, bridges
    assert rescue(read=dip6, package="DIP-6", pins=PINS40[:6], bodies=([6.5, 8.9],)) is None
    dip8 = dict(NO_DRAWING, name="DIP-8", pin_count=8)
    assert rescue(read=dip8, package="DIP-8", pins=PINS40[:8], bodies=([6.35, 9.81],)) == "DIP-8_W7.62mm"


def test_the_body_is_read_from_the_line_that_names_the_dip():
    assert SP.dip_bodies(["PDIP (40) 52.58 mm x 13.97 mm\n"], "DIP-40") == [[13.97, 52.58]]
    assert SP.dip_bodies(["PDIP (8)\nCFP 6.29 mm x 9.21 mm\n"], "DIP-8") == []      # a wrapped line is no DIP's
    assert SP.dip_bodies(["PDIP (40)\nPLCC (44) 16.58 mm x 16.58 mm\n"], "DIP-40") == []
    assert SP.dip_bodies(["SOIC (8) 4.90 mm x 3.91 mm\nPDIP (8) 9.81 mm x 6.35 mm\n"], "DIP-8") == [[6.35, 9.81]]
    assert SP.dip_bodies(["PDIP (8) 9.81 mm x 6.35 mm\n"], "SOIC-8") == []


def test_the_page_text_is_read_only_for_a_plain_dip():
    asked = []
    texts = lambda: asked.append(1) or [TI_TABLE]
    job = {"part": "X", "package": "LQFP-100"}
    assert SP.dip_job(NO_DRAWING, PINS40, job, texts)[0] is None and not asked
    assert SP.dip_job(NO_DRAWING, PINS40, dict(job, package="DIP-40"), texts)[0] == "DIP-40_W15.24mm" and asked


@lite
def test_the_cross_check_knows_the_rescue_as_the_librarian_does(tmp_path):
    pins = [{"num": n, "name": f"P{n}"} for n in PINS40]
    res = {"spec": NO_DRAWING, "symbol": {"pins": pins}, "sidecar": {},
           "needs_review": ["schema: (root): 'pad_table' is a required property"]}
    job = {"data": b"%PDF", "src_hash": "x", "part": "16550", "name": "U1", "package": "DIP-40", "fp_needed": True}

    class Rd(_Reader):
        out, cfg = tmp_path, {}
    assert CC.standard_possible(job, res, None, Rd(TI_TABLE))                    # the land does not stand on the read's
    assert not CC.standard_possible(job, res, None, None)                       # numbers (no reader: no page text)
    off = Rd(TI_TABLE)
    off.cfg = {"standard_land": "off"}
    assert not CC.standard_possible(job, res, None, off) and CC.held_anyway(off, job, res)
    # nothing for a second read to compare (no pitch, no body): held for a person, so no second read is paid for
    assert CC.held_anyway(Rd(TI_TABLE), job, res)
    with_body = dict(res, spec=dict(NO_DRAWING, body_width={"nom": 13.97}, body_length={"nom": 52.58}))
    assert CC.held_anyway(Rd(TI_TABLE), job, with_body) is None


def test_review_1209_the_dip_land_marks_pin_1_as_kicads_own_file_does():
    # kicad-footprints f8440fa: the generator draws a DIP's pad 1 roundrect, 0.25 mm corners on the 1.6 mm pad (rratio
    # 0.15625; the table's rows, which the rescue now builds too); the hand-drawn DIP-32_W7.62mm, which the table does
    # not hold, keeps a square pad 1 (dip_entry)
    import re
    for name in ("DIP-40_W15.24mm", "DIP-8_W7.62mm", "DIP-4_W7.62mm"):
        pad1 = re.search(r'\(pad "1" thru_hole (\w+) \(at 0 0\) \(size 1\.6 1\.6\) \(drill 0\.8\)[^\n]*', SP.build(name)[0])
        assert pad1 and pad1.group(1) == "roundrect" and "roundrect_rratio 0.156" in pad1.group(0), (name, pad1)
        assert SP.build(name)[0].count("thru_hole circle") == int(name[4:6].strip("_")) - 1, name
    assert "DIP-32_W7.62mm" not in SP.packages() and '(pad "1" thru_hole rect' in SP.build("DIP-32_W7.62mm")[0]
