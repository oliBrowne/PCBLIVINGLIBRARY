"""A plain DIP whose datasheet draws it nowhere gets KiCad's DIP land (110-part benchmark 2026-12-08, 16550: TI's
PC16550D sheet prints "PDIP (40) 52.58 mm x 13.97 mm" in its device table and draws only the PLCC). The land is fixed
by the pin count and the row spacing; the rows come from the body the PDF prints for the package, never from a bare
"DIP-40" (KiCad has DIP-40_W15.24mm and DIP-40_W25.4mm)."""
from ecadlib import crosscheck as CC, librarian as L, stdparts as SP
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
    assert not any(n.startswith("DIP-") for n in SP.packages())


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
    pins42 = [str(i) for i in range(1, 43)]                                     # a shrink DIP-42 called DIP-42:
    assert rescue(package="DIP-42", read=dict(NO_DRAWING, pin_count=42), pins=pins42, bodies=[[13.97, 37.0]]) is None
    assert rescue(package="DIP-42", read=dict(NO_DRAWING, pin_count=42), pins=pins42, bodies=[[13.97, 54.0]]) == \
        "DIP-42_W15.24mm"                                                       # its 2.54 mm body is one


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


def test_a_rescued_dip_still_gets_its_second_read():
    # held_anyway skips the second read only when nothing can stand in for the held read: KiCad's DIP land can,
    # so the pin names are still read twice
    res = {"spec": NO_DRAWING, "symbol": {"pins": [{"num": n, "name": f"P{n}"} for n in PINS40]},
           "needs_review": ["schema: (root): 'pad_table' is a required property"], "sidecar": {}}
    job = {"data": b"%PDF", "src_hash": "x", "part": "16550", "package": "DIP-40", "fp_needed": True}

    class Rd(_Reader):
        out = None
    assert CC.held_anyway(Rd(TI_TABLE), job, res) is None
