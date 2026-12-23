"""The checks that LIFT a hold, each run for real to its yes with a right input and to its no with a wrong one: a part that
a person would have looked at is released on their word alone. They read the maker's PDF (its words and where they stand:
land_text, pin_text) or compare two lands. The PDFs are made here from the words of real drawings
(tests/fixtures/placed_text.json) and, for a land, with its lines (tests/land_draw.py). The whole way through the
librarian is in tests/test_hold_matrix.py.
    python3 -m tests.run_all test_hold_lifts"""
import tempfile
from pathlib import Path
from unittest import mock

from ecadlib import footprint_gen as F, kicad_import as K, land_text as LT, librarian as L, rules as RU, stdparts as SP
from tests import land_draw as LD
from tests.test_hold_matrix import SRP, SRP_PADS, drawn_land, kicad_land, order, pdf, printed

# part: its body, the land its drawing shows (overall length, gap between the pads, pad width), and that drawing
LANDS = {"IHLP1616BZER2R2M11": ((4.45, 4.06), 5.639, 1.930, 2.286, LD.ihlp1616),
         "SRP4020-2R2M": ((4.4, 4.2), 6.0, 2.2, 1.5, LD.srp4020),
         "SRP7030-2R2M": ((7.3, 6.6), 8.7, 3.7, 3.5, lambda: LD.land_sheet(2.5, 3.5, 3.7, show=("span", "gap", "pad width"))[0])}


class Run(L.Run):
    """A librarian run with nothing but an output folder and one datasheet."""

    def __init__(self, folder, sheet=None):
        self.out, self.rules, self.http, self.sheet = Path(folder), RU.DEFAULTS, None, sheet

    def datasheet_pdf(self, *args):
        return self.sheet, "the maker's PDF"


def spec(body, pad):
    return {"name": "X", "package_type": "molded", "pin_count": 2, "body_length": body[0], "body_width": body[1], "height_max": 3.0,
            "land": {"pad_length": pad[0], "pad_width": pad[1], "pad_center": pad[2] / 2}}


def srp(length, width, centres):
    """The land of a Bourns SRP7030 as a KiCad footprint, with these pads."""
    return kicad_land("Inductor_SMD:L_Bourns_SRP7030", (length, width, centres), **SRP)["Inductor_SMD:L_Bourns_SRP7030"]


def test_a_pdfs_words_are_read_where_they_stand():
    # both readers: pdfium, and pypdf when pdfium cannot open the file
    page = [(72, 700, "Recommended Layout"), (286.5, 197.3, "6.0"), (337.3, 225.9, "1.5")]
    for read in (LT.placed_runs, LT._pypdf_runs):
        runs = {r[2]: r[:2] for r in read(pdf([page, [(100, 50, "page two")]]))[1]}
        for x, y, word in page:
            assert abs(runs[word][0] - x) < 2 and abs(runs[word][1] - y) < 2, (read.__name__, word, runs)
        assert [r[2] for r in read(pdf([page, [(100, 50, "page two")]]))[2]] == ["page two"], read.__name__
        assert read(b"no PDF") == {}


def test_only_the_land_the_pdf_draws_is_confirmed():
    for part, (body, span, gap, width, draw) in LANDS.items():
        right, sheet = ((span - gap) / 2, width, (span + gap) / 2), drawn_land(part, draw())
        wrong = {"the gap read as the pad length": (gap, width, span - gap), "the pads turned": (width, right[0], right[2]),
                 "a pad 0.3 mm longer": (right[0] + 0.3, width, right[2]), "a pad 0.1 mm wider": (right[0], width + 0.1, right[2]),
                 "the pads 0.1 mm further out": (right[0], width, right[2] + 0.1)}
        v = LT.check_pdf(sheet, spec(body, right), part)
        assert v["status"] == "agreed" and v["page"] == 1, (part, v)
        for what, pad in wrong.items():
            assert LT.check_pdf(sheet, spec(body, pad), part)["status"] == "unchecked", (part, what)
        # the drawing's lines say which number is which size: the numbers alone confirm no read, the right one either
        # (2026-12-07: they had confirmed a read that took the gap for the pad length)
        assert LT.check(LT._pypdf_runs(sheet), spec(body, right), part)["status"] == "unchecked", part
        for how in (LT.check_pdf, lambda sheet, *a: LT.check(LT._pypdf_runs(sheet), *a)):
            assert how(pdf(printed(part)), spec(body, right), part)["status"] == "unchecked", part
        assert LT.check_pdf(pdf([[f"{part} data sheet"]]), spec(body, right), part)["status"] == "unchecked", part
    assert LT.check_pdf(None, spec(body, right), part)["status"] == "unchecked"


def test_a_kicad_land_picked_by_name_is_confirmed_only_by_the_same_land():
    def lifted(theirs, doubt=(), **change):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "x.kicad_mod").write_text(theirs, encoding="utf-8")
            st = {"tried": [], "footprint": {"source": "kicad:Inductor_SMD:L_X", "kicad_mod": "x.kicad_mod"}, "verify": [
                "footprint Inductor_SMD:L_X chosen by footprint named after the MPN's series: compare with the datasheet land pattern"]}
            got = Run(d).kicad_land_confirmed(st, {"spec": dict(spec((7.3, 6.6), SRP_PADS), **change), "needs_review": list(doubt)})
            assert got == (not st["verify"]), st                     # the hold goes with the yes, and only with it
            return got
    assert lifted(srp(*SRP_PADS)) and lifted(srp(2.5, 3.5, 6.4))     # the same land, and one within its tolerance
    assert not lifted(srp(2.5, 3.5, 6.6))                            # the pads 0.2 mm further out
    assert not lifted(srp(2.1, 3.5, 6.2))                            # and 0.4 mm shorter
    assert not lifted(srp(*SRP_PADS), doubt=["the PDF does not seem to name the part"])
    assert not lifted(srp(*SRP_PADS), land=None, terminal_length=1.6, terminal_width=3.0)       # pads by rule, not the maker's


def test_a_kicad_land_for_the_series_vouches_only_for_the_same_land():
    def verdict(theirs, refs=("Inductor_SMD:L_Bourns_SRP7030",)):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "x.kicad_mod").write_text(F.build(spec((7.3, 6.6), SRP_PADS))[0], encoding="utf-8")
            st = {"tried": [], "verify": [], "found": {}, "maker": "Bourns", "footprint": {"source": "datasheet:u", "kicad_mod": "x.kicad_mod"}}
            res = {"cross_check": {"status": "self-checked", "mode": "auto", "checks": [], "source": "x"}, "needs_review": []}
            run = Run(d)
            run.kicad = lambda: mock.Mock(series_lands=lambda *a: list(refs))
            with mock.patch.object(K, "load_footprint", lambda ref, http: (theirs, None)):
                return run.series_land_agrees(st, res, {"part": "SRP7030-2R2M"})["cross_check"]["status"]
    assert verdict(srp(*SRP_PADS)) == "agreed"
    assert verdict(srp(2.1, 3.5, 6.2)) == "self-checked"             # KiCad's pads are 0.4 mm shorter
    assert verdict(srp(2.5, 3.5, 6.8)) == "self-checked"             # and 0.3 mm further out
    assert verdict(srp(*SRP_PADS), refs=()) == "self-checked"        # no land of this series


def test_a_family_pinout_is_confirmed_only_in_the_datasheets_order():
    def agrees(symbol, mpn, sheet):
        text, name = SP.symbol_text(symbol, mpn)
        st = {"tried": [], "verify": [], "found": {}, "footprint": {"source": "standard:Package_TO_SOT_SMD:SOT-23"}}
        return bool(Run(".", sheet).pinout_agrees(st, {}, {}, {"src_package": "SOT-23-3"}, mpn, text, name))
    drawing = pdf(printed("NTR4003NT3G"))                            # 1 Gate, 2 Source, 3 Drain beside the marking
    assert agrees("NMOS:GSD", "NTR4003NT3G", drawing)
    for wrong in ("NMOS:GDS", "NMOS:SGD", "NMOS:DGS"):
        assert not agrees(wrong, "NTR4003NT3G", drawing), wrong
    table = pdf(order("MMBT3904LT1G", "SOT-23", "B", "E", "C"))      # and as a pin table
    assert agrees("NPN:BEC", "MMBT3904LT1G", table) and not agrees("NPN:EBC", "MMBT3904LT1G", table)
    assert not agrees("NMOS:GSD", "NTR4003NT3G", pdf([["NTR4003NT3G data sheet"]]))


def test_a_diodes_order_is_the_one_its_datasheet_draws():
    def drawn(sheet, mpn="BAT54LT1G", **row):
        st = {"tried": [], "verify": [], "found": {}, "footprint": {"source": "standard:Package_TO_SOT_SMD:SOT-23"}}
        return Run(".", sheet and pdf(sheet)).diode_order(st, {}, {}, {"src_mpn": mpn, **row}, mpn, "D")
    page, styles = printed("BAT54LT1G")                              # "CASE 318 STYLE 8", and the case's table of styles
    turned = [(x, y, {"ANODE": "CATHODE", "CATHODE": "ANODE"}.get(word, word)) for x, y, word in styles]
    assert drawn([page, styles]) == "ANK"                            # 1 anode, 2 not connected, 3 cathode
    assert drawn([page, turned]) == "KNA"                            # another table, another order: never a fixed one
    assert drawn([page]) is None                                     # the style it names is not in the PDF
    assert drawn([[*page, (437.6, 540.0, "CASE 318"), (440.2, 532.0, "STYLE 9")], styles]) is None    # two styles named
    assert drawn([page, styles], src_several=True) is None           # the number is sold by several makers
    assert drawn([["BAT54LT1G data sheet"]]) is None and drawn(None) is None


def test_a_makers_land_replaces_the_standard_one_only_when_it_covers_the_leads():
    # no hold: which of two lands is built. SOIC-8: lead tips 3.0 mm out, feet 0.4 to 1.27 mm long, leads 0.41 mm wide
    name = "SOIC-8_3.9x4.9mm_P1.27mm"
    entry = SP.spec(name)
    size = {k: F.dim(entry[k])[1] for k in ("lead_span", "terminal_length", "terminal_width")}
    tip, heel, wide = size["lead_span"] / 2, size["lead_span"] / 2 - size["terminal_length"], size["terminal_width"]

    def covers(outer, inner, width):
        land = {"pad_length": round(outer - inner, 4), "pad_width": round(width, 4), "pad_center": round((outer + inner) / 2, 4)}
        return L.covers_foot(F.build(dict(entry, land=land))[0], entry)[0]
    assert covers(tip, heel, wide) and covers(tip + 0.3, heel - 0.3, wide + 0.1)
    assert not covers(tip - 0.1, heel, wide) and not covers(tip, heel + 0.1, wide) and not covers(tip, heel, wide - 0.04)


if __name__ == "__main__":
    from tests.run_all import main
    raise SystemExit(main(["test_hold_lifts"]))
