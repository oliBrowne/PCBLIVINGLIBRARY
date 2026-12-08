"""Checks on EasyEDA footprints before they are built (ecadlib.easyeda_check, librarian.easyeda_land). The live 110-part
benchmark of 2026-12-07 built 10 parts wrong, all from EasyEDA footprints: a 9-pad LFPAK33, a power package numbered
another way, chip and QFP lands that are not the standard land. Run:  python -m tests.test_easyeda_check"""
import copy, json, re, tempfile
from pathlib import Path

from ecadlib import easyeda_check as EK, stdparts as SP
from tests import test_librarian as TL


def _fp(pads):
    """A .kicad_mod with smd pads [(number, x, y, w, h)]."""
    body = "\n".join(f'  (pad "{n}" smd rect (at {x} {y}) (size {w} {h}) (layers "F.Cu" "F.Paste" "F.Mask"))'
                     for n, x, y, w, h in pads)
    return f'(footprint "T" (layer "F.Cu")\n{body}\n)\n'


def _std(name):
    return SP.build(name)[0]


def _renumber(text, swap):
    """Swap pad numbers a <-> b in a .kicad_mod."""
    def sub(m):
        n = m.group(1)
        return f'(pad "{swap.get(n, n)}"'
    return re.sub(r'\(pad "([^"]*)"', sub, text)


def test_package_pins_reads_the_pin_count_of_a_package_name():
    assert EK.package_pins("SOIC-8_L4.9-W3.9-P1.27-LS6.0-BL") == ("SOIC", 8)
    assert EK.package_pins("LQFP-100_L14.0-W14.0-P0.50-LS16.0-BL") == ("LQFP", 100)
    assert EK.package_pins("SOT-23-6") == ("SOT", 6) and EK.package_pins("TO-252-5_L6.5-W6.1") == ("TO", 5)
    assert EK.package_pins("PG-TO252-5-11") == ("PG-TO", 5)
    assert EK.package_pins('8-SOIC (0.154", 3.90mm Width)') == ("SOIC", 8)
    assert EK.package_pins("8-PowerTDFN") == ("POWERTDFN", 8)
    assert EK.package_pins("SC-59, SOT-23-3") == ("SOT", 3)
    assert EK.package_pins("HTSSOP-16-1EP") == ("HTSSOP", 16) and EK.package_pins("DIP8") == ("DIP", 8)
    for none in ("SOT-23", "TO-220", "LFPAK33", "LFPAK56", "SOT-1210_L3.3-W2.6", "DualCool-88-8", "0805", "C0201", "SMA", "SOD-123", "SC-70", ""):
        assert EK.package_pins(none) is None, none


def test_count_problem_holds_pads_past_the_package_pin_count():
    soic = _std("SOIC-8_3.9x4.9mm_P1.27mm")
    assert EK.count_problem(soic, ["SOIC-8_ODD"]) is None
    ep = soic.replace(")\n", ")\n", 1).rstrip()[:-1] + '  (pad "9" smd rect (at 0 0) (size 2 3) (layers "F.Cu"))\n)\n'
    assert EK.count_problem(ep, ["SOIC-8_ODD"]) is None                       # an exposed pad numbered 9 fits
    ten = ep[:-2] + '  (pad "10" smd rect (at 0 1) (size 1 1) (layers "F.Cu"))\n)\n'
    assert "pad 10" in EK.count_problem(ten, ["SOIC-8_ODD"])
    gap = _renumber(soic, {"4": "9"})                                        # lead 4 numbered 9: no pad 4
    assert "no pad 4" in EK.count_problem(gap, ["SOIC-8_ODD"])
    nine = _fp([(str(i), i, 0, 0.5, 1) for i in range(1, 10)])               # 9 pads on a 5-pin power package
    assert "pad 9" in EK.count_problem(nine, ["PG-TO252-5-11"])
    assert EK.count_problem(_fp([("1", 0, 0, 1, 1), ("2", 2, 0, 1, 1), ("4", 4, 0, 1, 1), ("5", 6, 0, 1, 1),
                                 ("3", 2, 5, 5, 5)]), ["TO-252-5"]) is None   # lead 3 cut, the tab is pin 3: fits
    # BTS6143D's EasyEDA land (live benchmark 2026-12-07): lead 3 cut and the tab numbered 6, not 3 as the maker does
    bts = _fp([("1", 0, 0, 1, 1), ("2", 2, 0, 1, 1), ("4", 4, 0, 1, 1), ("5", 6, 0, 1, 1), ("6", 2, 5, 5, 5)])
    assert "no pad 3 but a pad 6" in EK.count_problem(bts, ["TO-252-5_L6.5-W6.1-P1.14-LS10.0-BR"])
    assert "pad 6, while its package 'TO-252-4' has 4 pins" in EK.count_problem(bts, ["TO-252-4"])
    assert EK.count_problem(nine, ["LFPAK33", "SOT-23"]) is None              # no pin count named: nothing said


def test_pads_placed_alike_takes_a_turned_or_resized_land_and_refuses_a_renumbered_one():
    soic = _std("SOIC-8_3.9x4.9mm_P1.27mm")
    assert EK.pads_placed_alike(soic, soic)[0]
    turned = _fp([(n, -y, x, h, w) for n, x, y, w, h in EK._pads(soic)])
    ok, how = EK.pads_placed_alike(turned, soic)
    assert ok and "turned" in how, how
    smaller = _fp([(n, x * 0.97, y, w * 0.8, h * 0.9) for n, x, y, w, h in EK._pads(soic)])
    assert EK.pads_placed_alike(smaller, soic)[0] and not EK.lands_within(smaller, soic)
    assert EK.lands_within(soic, soic) and EK.lands_within(turned, soic)
    mirrored = _renumber(soic, {"1": "4", "4": "1", "2": "3", "3": "2", "5": "8", "8": "5", "6": "7", "7": "6"})
    ok, why = EK.pads_placed_alike(mirrored, soic)
    assert not ok and "not numbered where" in why, why
    swapped = _renumber(soic, {"1": "2", "2": "1"})                          # one pair: pin 1 on pin 2's pad
    assert not EK.pads_placed_alike(swapped, soic)[0]
    lfpak = _std("LFPAK33")
    nine = _fp([(str(i), 0.65 * i, 0, 0.4, 1) for i in range(1, 10)])
    ok, why = EK.pads_placed_alike(nine, lfpak)
    assert not ok and "9 pad numbers" in why, why


def test_split_exposed_pad_is_placed_alike_but_not_the_same_land():
    qfn = next(n for n in SP.packages() if n.startswith("QFN-16-1EP_3x3mm"))
    std = _std(qfn)
    pads = EK._pads(std)
    ep = max(pads, key=lambda p: p[3] * p[4])
    n, x, y, w, h = ep
    split = [p for p in pads if p is not ep] + [(n, x + dx * w / 4, y + dy * h / 4, w / 2.2, h / 2.2)
                                                for dx in (-1, 1) for dy in (-1, 1)]
    text = _fp(split)
    assert EK.pads_placed_alike(text, std)[0] and not EK.lands_within(text, std)


# ---------------------------------------------------------------- in the librarian (synthetic EasyEDA payloads)

BOM_HEAD = TL.BOM.split("\n")[0]


def _ee(mpn, lcsc, shapes=None, title=None):
    e = TL.ee_as(mpn, lcsc)
    pd = e["result"]["packageDetail"]
    if shapes is not None:
        pd["dataStr"]["shape"] = shapes + [s for s in pd["dataStr"]["shape"] if not s.startswith("PAD~")]
    if title is not None:
        pd["title"] = pd["dataStr"]["head"]["c_para"]["package"] = title
        e["result"]["dataStr"]["head"]["c_para"]["package"] = title
    return e


def _run(bom_line, ee):
    lcsc = ee["result"]["lcsc"]["number"]
    with tempfile.TemporaryDirectory() as d:
        items, _ = TL.run(d, TL.FakeHTTP({lcsc: ee}), bom=BOM_HEAD + "\n" + bom_line + "\n", sources=["easyeda"])
        return next(iter(items.values()))


def _pad(n, x, y, w=2.3622, h=3.5433):
    return f"PAD~RECT~{x}~{y}~{w}~{h}~1~~{n}~0~~0~gge{n}~0~~Y~0"


SOT23 = [_pad(1, 3996.2598, 3003.937), _pad(2, 4003.7402, 3003.937), _pad(3, 4000.0, 2996.063)]


def test_a_renumbered_easyeda_land_is_not_used_nor_its_symbol():
    # pads 1 and 3 swapped against SOT-23's: the collector on the base's pad
    bad = [_pad(3, 3996.2598, 3003.937), _pad(2, 4003.7402, 3003.937), _pad(1, 4000.0, 2996.063)]
    it = _run("Q1,1,EEPART9,,ACME,EEPART9,C2009,EasyEDA-only part,", _ee("EEPART9", "C2009", bad))
    assert it["source"] == {"symbol": None, "footprint": None}, it["source"]
    tried = " | ".join(it["librarian"]["tried"])
    assert "not used, nor its symbol" in tried and "standard land SOT-23" in tried, tried
    assert it["status"] == "held"


def test_easyeda_land_that_is_the_standard_land_is_used_as_it_is():
    std = EK._pads(_std("SOT-23"))                       # the standard SOT-23 drawn in EasyEDA's units (10 mil)
    shapes = [_pad(n, round(4000 + x / 0.254, 4), round(3000 + y / 0.254, 4), round(w / 0.254, 4), round(h / 0.254, 4))
              for n, x, y, w, h in std]
    it = _run("Q1,1,EEPART8,,ACME,EEPART8,C2008,EasyEDA-only part,", _ee("EEPART8", "C2008", shapes))
    assert it["source"]["footprint"] == "easyeda:C2008", (it["source"], it["librarian"]["tried"])
    assert any("the standard land SOT-23" in t for t in it["librarian"]["tried"]), it["librarian"]["tried"]
    assert any("EasyEDA C2008 conversion" in v for v in it["verify"])           # still held for a person's look


def test_easyeda_land_sized_otherwise_gets_the_standard_land_and_keeps_its_symbol():
    # the synthetic SOT-23: the standard land's three pads, numbered alike, 0.6 x 0.9 mm instead of 1.475 x 0.6 mm
    it = _run("Q1,1,EEPART4,,ACME,EEPART4,C2004,EasyEDA-only part,", TL.ee_as("EEPART4", "C2004"))
    assert it["source"] == {"symbol": "easyeda:C2004", "footprint": "standard:Package_TO_SOT_SMD:SOT-23"}, it["source"]
    assert any("numbered alike" in t and "standard land is built" in t for t in it["librarian"]["tried"])
    assert any("EasyEDA C2004 conversion" in v for v in it["verify"])           # the symbol still waits for a look
    assert "model" not in it["footprint"]                                         # (EasyEDA's 3D model went with it)


def test_easyeda_package_that_is_not_the_lines_package_is_not_used():
    # the BOM's footprint column says SOT-23; EasyEDA's footprint for this LCSC number is JLCPCB's real SOIC-8
    ee = TL.ee_as("EEPART7", "C2007", TL.SOIC8)
    ee["result"]["packageDetail"]["title"] = ee["result"]["dataStr"]["head"]["c_para"]["package"] = \
        "SOIC-8_L4.9-W3.9-P1.27-LS6.0-BL"
    it = _run("Q1,1,EEPART7,SOT-23,ACME,EEPART7,C2007,EasyEDA-only part,", ee)
    assert it["source"]["footprint"] != "easyeda:C2007" and it["source"]["symbol"] != "easyeda:C2007", it["source"]
    tried = " | ".join(it["librarian"]["tried"])
    assert "is SOIC-8_3.9x4.9mm_P1.27mm, this line's is SOT-23" in tried, tried


def test_easyeda_pads_past_the_pin_count_of_a_package_with_no_standard_land():
    shapes = [_pad(i, 3990 + 5 * i, 3000) for i in range(1, 10)] + [_pad(9, 4010, 3010, 20, 10)]
    it = _run("Q1,1,EEPART6,,ACME,EEPART6,C2006,power MOSFET,", _ee("EEPART6", "C2006", shapes, "PG-TO252-5-11_ODD"))
    assert it["source"]["footprint"] != "easyeda:C2006", it["source"]
    assert any("pad 9, while its package" in t for t in it["librarian"]["tried"]), it["librarian"]["tried"]


def test_easyeda_land_of_an_unknown_package_with_fitting_pads_is_used():
    it = _run("Q1,1,EEPART5,,ACME,EEPART5,C2005,EasyEDA-only part,", _ee("EEPART5", "C2005", SOT23, "ODD-3_PACKAGE"))
    assert it["source"] == {"symbol": "easyeda:C2005", "footprint": "easyeda:C2005"}, it["source"]


# ---------------------------------------------------------------- the independent review of 2026-12-07

def _titled(e, title):
    pd = e["result"]["packageDetail"]
    pd["title"] = pd["dataStr"]["head"]["c_para"]["package"] = e["result"]["dataStr"]["head"]["c_para"]["package"] = title
    return e


def test_a_smaller_package_whose_pads_sit_near_the_lines_is_refused():
    # BOM SOT-23-5, EasyEDA's land is SC-70-5 (0.65 mm pitch): within 0.3 mm pad by pad, but another package
    ee = _titled(TL.ee_land("EEPART3", "C2003", "SOT-353_SC-70-5"), "SC-70-5_L2.0-W1.3-P0.65-LS2.1-BR")
    it = _run("U1,1,EEPART3,SOT-23-5,ACME,EEPART3,C2003,some part,", ee)
    assert it["source"] == {"symbol": None, "footprint": None}, it["source"]
    assert any("this line's is SOT-23-5" in t for t in it["librarian"]["tried"]), it["librarian"]["tried"]
    b = lambda n: SP.build(n)[0]
    assert not EK.same_frame(b("MSOP-8_3x3mm_P0.65mm"), b("TSSOP-8_4.4x3mm_P0.65mm"))[0]
    assert not EK.same_frame(b("C_0402_1005Metric"), b("C_0603_1608Metric"))[0]


def test_a_near_square_land_renumbered_by_a_quarter_turn_is_refused():
    for n in ("SOT-343_SC-70-4", "SC-82AB"):
        t = _std(n)
        turned = re.sub(r'\(pad "([1-4])"', lambda m: f'(pad "{int(m.group(1)) % 4 + 1}"', t)
        assert EK.pads_placed_alike(t, t)[0] and not EK.pads_placed_alike(turned, t)[0], n
    soic = _std("SOIC-8_3.9x4.9mm_P1.27mm")                       # exactly symmetric: turned 180 is the same land
    assert EK.self_turns(EK._centred(EK._pads(soic)), EK.PLACE_TOL) == []


def test_a_diode_keeps_its_own_land_with_its_own_symbol():
    # KiCad's D_ land has pad 1 = cathode; which end EasyEDA's symbol calls pin 1 is not known: not mixed
    pads = [_pad(1, 4000 - 1.7 / 0.254, 3000, 1.0 / 0.254, 1.3 / 0.254), _pad(2, 4000 + 1.7 / 0.254, 3000, 1.0 / 0.254, 1.3 / 0.254)]
    e = _ee("DPART1", "C2010", pads, "SOD-123_L2.8-W1.8-LS3.7-RD")
    it = _run("D1,1,DPART1,SOD-123,ACME,DPART1,C2010,Schottky diode 40V 1A SOD-123,", e)
    assert it["source"] == {"symbol": "easyeda:C2010", "footprint": "easyeda:C2010"}, it["source"]
    assert any("polarized" in t for t in it["librarian"]["tried"])


def test_a_chip_capacitor_on_easyedas_resized_land_is_built_by_the_standard_source():
    e = _titled(_live("C3018562"), "C0805")
    with tempfile.TemporaryDirectory() as d:
        bom = BOM_HEAD + "\nC1,1,100nF,0805,KEMET,C0805C104K5RACTU,C3018562,\"CAP CER 0.1UF 50V X7R 0805\",\n"
        items, _ = TL.run(d, TL.FakeHTTP({"C3018562": e}), bom=bom, sources=["easyeda", "standard"])
    it = next(iter(items.values()))
    assert it["source"] == {"symbol": "standard:C", "footprint": "standard:Capacitor_SMD:C_0805_2012Metric"}, it["source"]
    assert not any("EasyEDA" in v for v in it["verify"]), it["verify"]


def test_easyedas_symbol_is_not_taken_beside_another_sources_land_it_was_not_numbered_for():
    d0 = _live("C5423")
    swap = {"1": "4", "4": "1", "2": "3", "3": "2", "5": "8", "8": "5", "6": "7", "7": "6"}
    sh = d0["result"]["packageDetail"]["dataStr"]["shape"]
    d0["result"]["packageDetail"]["dataStr"]["shape"] = [
        "~".join(f[:8] + [swap.get(f[8], f[8])] + f[9:]) if (f := x.split("~"))[0] == "PAD" else x for x in sh]
    with tempfile.TemporaryDirectory() as d:
        bom = BOM_HEAD + "\nU1,1,LM358DR,SOIC-8_3.9x4.9mm_P1.27mm,TI,LM358DR,C5423,test part,\n"
        items, _ = TL.run(d, TL.FakeHTTP({"C5423": d0}), bom=bom, sources=["kicad", "easyeda"])
    it = next(iter(items.values()))
    assert it["source"]["symbol"] is None and it["source"]["footprint"].startswith("kicad:"), it["source"]
    assert any("symbol not used" in t for t in it["librarian"]["tried"]), it["librarian"]["tried"]


def test_package_names_that_are_not_pin_counts():
    assert EK.package_pins("QFN 4x4-24") is None and EK.package_pins("DFN 3x3") is None
    assert EK.package_pins("PowerPAK SO-8") == ("POWERSO", 8) and EK.package_pins("SO-8FL") == ("POWERSO", 8)
    five = _fp([("1", 0, 0, 1, 1), ("2", 1.27, 0, 1, 1), ("3", 2.54, 0, 1, 1), ("4", 3.81, 0, 1, 1), ("5", 2, 4, 4, 3)])
    assert EK.count_problem(five, ["PowerPAK SO-8"]) is None and EK.count_problem(five, ["SOIC-8"])


# ---------------------------------------------------------------- the live benchmark's real EasyEDA answers

LIVE = Path(__file__).parent / "fixtures" / "easyeda_live"


def _live(lcsc):
    d = json.loads((LIVE / f"{lcsc}.json").read_text(encoding="utf-8"))
    assert d.pop("_fixture").startswith("REAL:")
    return d


def test_the_benchmarks_easyeda_parts_are_built_right_or_not_at_all():
    """2026-12-07, live 110-part benchmark on main 4d16ab5: these four were built wrong from EasyEDA's footprints. Each
    is now built on KiCad's land for it, or not built from EasyEDA at all (BTS6143D: tab numbered 6, not the maker's
    3). Scored against the benchmark's own KiCad references."""
    from ecadlib import footprint_bench as B
    from ecadlib.eval import runner as R, score as S
    data = json.loads((Path(R.__file__).parent / "sets" / "kicad-v1.json").read_text(encoding="utf-8"))
    by = {c["mpn"]: c for c in data["cases"]}
    lines = {"C95232": ("U1", "BTS6143D"), "C458171": ("Q1", "BUK7M10-40EX"), "C3018562": ("C1", "C0805C104K5RACTU"),
             "C49062": ("C2", "CL03A104KP3NNNC")}
    bom = BOM_HEAD + "\n" + "\n".join(
        f"{des},1,{'100nF' if des.startswith('C') else mpn},{by[mpn]['package']},{by[mpn]['manufacturer']},{mpn},{lc},"
        f"\"{by[mpn]['description'].replace(chr(34), '')}\"," for lc, (des, mpn) in lines.items()) + "\n"
    with tempfile.TemporaryDirectory() as d:
        items, _ = TL.run(d, TL.FakeHTTP({lc: _live(lc) for lc in lines}), bom=bom, sources=["easyeda", "standard"])
        got = {}
        for it in items.values():
            mpn = next(p["value"] for p in it["parameters"] if p["name"] == "Manufacturer Part Number")
            fp = (it.get("footprint") or {}).get("kicad_mod")
            ok = None
            if fp:
                mine = B.numbers((Path(d) / "out" / fp).read_text(encoding="utf-8"))
                ok = S.score(mine, R.reference_numbers(by[mpn], {}, data["references"]), None, None, None)["pass"]
            got[mpn] = (str(it["source"]["footprint"]), ok, it["librarian"]["tried"])
    assert got["BTS6143D"][0] == "None" and any("no pad 3 but a pad 6" in t or "has 4 pins" in t
                                                  for t in got["BTS6143D"][2]), got["BTS6143D"]
    for mpn, land in (("BUK7M10-40EX", "LFPAK33"), ("C0805C104K5RACTU", "C_0805_2012Metric"),
                      ("CL03A104KP3NNNC", "C_0201_0603Metric")):
        assert got[mpn][0].startswith("standard:") and got[mpn][0].endswith(":" + land) and got[mpn][1], (mpn, got[mpn])


def _case(mpn):
    from ecadlib.eval import runner as R
    data = json.loads((Path(R.__file__).parent / "sets" / "kicad-v1.json").read_text(encoding="utf-8"))
    c = next(c for c in data["cases"] if c["mpn"] == mpn)
    er = R.load_errata("kicad-v1")
    return c, er, R.reference_numbers(c, er, data["references"])


def test_a_land_checked_by_hand_scores_a_part_any_source_built():
    """ISL8117FVEZ (live benchmark 2026-12-07): the set's KiCad reference is TI's HTSSOP-16 with a 3.4 x 5 mm exposed
    pad; Renesas M16.173A has 3 x 3, and the set's errata hold its land checked by hand. The standard land built for it
    (EP 3 x 3, pads 1.55 x 0.4 at +-2.875) follows that land, so it is scored right whichever source built it, not only
    a datasheet read. LTV-352T's EasyEDA land (1.3 x 0.595 at +-3.15) is not Lite-On's (1.0 x 0.8 at +-3.25): still a
    miss."""
    from ecadlib import footprint_bench as B
    from ecadlib.eval import runner as R, score as S
    c, er, ref = _case("ISL8117FVEZ")
    mine = B.numbers(_std("HTSSOP-16-1EP_4.4x5mm_P0.65mm_EP3x3mm"))
    sc = S.score(mine, ref, None, None, None)
    assert not sc["pass"]
    assert R.other_source_land("standard", sc, er.get(c["mpn"]), mine) is True
    assert R.other_source_land("datasheet", sc, er.get(c["mpn"]), mine) is False   # the read's own path decides that
    c, er, ref = _case("LTV-352T")
    ee = [("1", -3.15, -1.27), ("2", -3.15, 1.27), ("3", 3.15, 1.27), ("4", 3.15, -1.27)]
    mine = B.numbers(_fp([(n, x, y, 1.3, 0.595) for n, x, y in ee]))
    sc = S.score(mine, ref, None, None, None)
    assert not sc["pass"] and R.other_source_land("easyeda", sc, er.get(c["mpn"]), mine) is False
    maker = dict(B.numbers(_fp([(n, x * 3.25 / 3.15, y, 1.0, 0.8) for n, x, y in ee])), courtyard=[-4.0, -2.0, 4.0, 2.0])
    sc = S.score(maker, ref, None, None, None)
    assert R.other_source_land("easyeda", sc, er.get(c["mpn"]), maker) is True


def test_a_hand_checked_land_does_not_excuse_a_slid_pad_or_a_courtyard_off_the_pads():
    """Review 2026-12-07: the land's numbers check pad size and the distance across the rows only. A pad slid along its
    row into its neighbour, or a courtyard missing or not around the pads, is still a miss for a part no read built."""
    from ecadlib import footprint_bench as B
    from ecadlib.eval import runner as R, score as S
    c, er, ref = _case("ISL8117FVEZ")
    std = _std("HTSSOP-16-1EP_4.4x5mm_P0.65mm_EP3x3mm")
    slid = B.numbers(std)
    slid["pads"] = [[p[0], p[1], p[2] + (0.3 if p[0] == "5" else 0)] + list(p[3:]) for p in slid["pads"]]
    sc = S.score(slid, ref, None, None, None)
    assert not sc["pass"] and R.other_source_land("standard", sc, er.get(c["mpn"]), slid) is False
    bare = dict(B.numbers(std), courtyard=[])
    sc = S.score(bare, ref, None, None, None)
    assert R.other_source_land("standard", sc, er.get(c["mpn"]), bare) is False
    tiny = dict(B.numbers(std), courtyard=[-0.5, -0.5, 0.5, 0.5])
    sc = S.score(tiny, ref, None, None, None)
    assert R.other_source_land("standard", sc, er.get(c["mpn"]), tiny) is False


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
