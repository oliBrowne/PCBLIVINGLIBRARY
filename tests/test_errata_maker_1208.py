"""Two benchmark parts that a fresh read can now build, checked by hand against the PDFs the 2026-12-06 run read, so
a right build is not scored as built wrong (110-part benchmark, 2026-12-08):

- C3D08060G: Wolfspeed's p5 Recommended Solder Pad Layout (Rev. H) differs from KiCad's TO-263-2_TabPin1 by about a
  millimetre, and the maker's land is the truth (Oliver 2026-10-21), as for C3D02065E. The case is scored against the
  maker's land, numbered as KiCad numbers it (the tab is on pin 1's net).
- BCV61: Nexperia's p1 pinning names pin 1 "collector TR2; base TR1 and TR2"; KiCad names it C2 only. Our C2/B1/B2 is
  the datasheet's name; another pin's name there is still a miss."""
from ecadlib.eval import runner as R, score as S

# built from Wolfspeed's p5 land as printed, leads down: lead pads 1.540 x 3.556 at +-2.540, tab 10.668 x 8.890,
# 15.990 from the tab's far edge to the leads' far edge
MAKER = {"pads": [["1", -2.54, 6.217, 1.54, 3.556, 0.0], ["2", 2.54, 6.217, 1.54, 3.556, 0.0],
                  ["1", 0.0, -3.55, 10.668, 8.89, 0.0]], "courtyard": [-5.6, -8.25, 5.6, 8.25]}


def _case(mpn):
    data, er = R.load_set("kicad-v1"), R.load_errata("kicad-v1")
    return data, er, next(c for c in data["cases"] if c["mpn"] == mpn)


def test_c3d08060g_is_scored_against_wolfspeeds_land():
    data, er, case = _case("C3D08060G")
    assert R.reference_for(case, er) == "Maker:Wolfspeed_TO-263-2_Recommended_Solder_Pad_Layout"
    ref = R.reference_numbers(case, er, data["references"])
    pins = [("1", "K"), ("2", "A")]
    assert S.score(MAKER, ref, pins, case["pins"])["pass"]
    assert S.score(S._turn(MAKER, 1), ref, pins, case["pins"])["pass"]          # the same land drawn leads-left
    # the tab numbered on its own, on pin 1's net, is pin 1 (as for C3D02065E)
    tab3 = dict(MAKER, pads=[p if i < 2 else ["3"] + p[1:] for i, p in enumerate(MAKER["pads"])])
    assert S.score(tab3, ref, pins + [("3", "K")], case["pins"])["pass"]
    # against KiCad's TabPin1 the maker's land is about a millimetre off: without the erratum, a right build fails
    kicad = data["references"][case["footprint"]]
    res = S.score(MAKER, kicad, pins, case["pins"])
    assert not res["pass"] and not res["fields"]["pads"]["ok"], res["errors"]


def test_c3d08060g_with_the_tab_on_the_anode_or_the_leads_swapped_still_fails():
    data, er, case = _case("C3D08060G")
    ref = R.reference_numbers(case, er, data["references"])
    tab_on_anode = dict(MAKER, pads=MAKER["pads"][:2] + [["2"] + MAKER["pads"][2][1:]])
    assert not S.score(tab_on_anode, ref, [("1", "K"), ("2", "A")], case["pins"])["pass"]
    swapped = dict(MAKER, pads=[["2"] + MAKER["pads"][0][1:], ["1"] + MAKER["pads"][1][1:], MAKER["pads"][2]])
    assert not S.score(swapped, ref, [("1", "K"), ("2", "A")], case["pins"])["pass"]


def _names(mine, case, er):
    sc = S.score(None, None, mine, case["pins"])
    R.apply_errata(sc, mine, er.get(case["mpn"]), case["pins"])
    return sc["fields"]["symbol_names"]


def test_bcv61_pin_1_named_with_all_its_functions_is_the_datasheets_name():
    _, er, case = _case("BCV61")
    assert _names([("1", "C2/B1/B2"), ("2", "C1"), ("3", "E1"), ("4", "E2")], case, er)["ok"]
    assert _names([("1", "C2/B2/B1"), ("2", "C1"), ("3", "E1"), ("4", "E2")], case, er)["ok"]   # order-free
    assert _names([("1", "C2"), ("2", "C1"), ("3", "E1"), ("4", "E2")], case, er)["ok"]         # KiCad's own


def test_bcv61_other_names_still_miss():
    _, er, case = _case("BCV61")
    # pin 1 and 2 swapped, a function left out, or the right pin 1 with another pin wrong
    assert not _names([("1", "C1"), ("2", "C2/B1/B2"), ("3", "E1"), ("4", "E2")], case, er)["ok"]
    assert not _names([("1", "C2/B1"), ("2", "C1"), ("3", "E1"), ("4", "E2")], case, er)["ok"]
    assert not _names([("1", "C2/B1/B2"), ("2", "C2/B1/B2"), ("3", "E1"), ("4", "E2")], case, er)["ok"]
    assert not _names([("1", "C2/B1/B2"), ("2", "C1"), ("3", "E2"), ("4", "E1")], case, er)["ok"]
