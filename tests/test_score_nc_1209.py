"""The scorer's "N/C" (110-part benchmark, 2026-12-09, AL8860MP).

Diodes' AL8860 datasheet (DS39014 Rev. 8 - 2, April 2026) p2 Pin Descriptions, MSOP-8EP column: "7 | N/C | No
Connection". KiCad's Driver_LED:AL8860MP names pin 7 "NC". norm_name() took the slash for a multi-function pin's names
and sorted them, so "N/C" became "CN": a symbol with the datasheet's own name failed on that pin, and an "N/C" pin that
KiCad's symbol leaves out was scored as a wrong extra pin (score_symbol forgives extra no-connect pins). one_of()'s
comment already says N/C is no-connect (Greptile #184); NC_RX lists "N/C" but norm_name() never gave it.

The same table names the exposed pad "EP" ("Exposed pad. Connect to GND and thermal mass for enhanced thermal impedance.
Should not be used as electrical ground conduction path."), KiCad "GND" (pin 9): one name of nine, inside the scorer's
names tolerance (TOL["names"] 0.8), so no erratum is needed for it."""
from ecadlib.eval import runner as R, score as S

OURS = [("1", "SET"), ("2", "GND"), ("3", "GND"), ("4", "CTRL"), ("5", "SW"), ("6", "SW"), ("7", "N/C"), ("8", "VIN"),
        ("9", "EP")]


def test_n_slash_c_is_no_connect():
    assert S.norm_name("N/C") == S.norm_name("NC") == S.norm_name("n/c") == S.norm_name("N/C.") == "NC"
    assert S.NC_RX.match(S.norm_name("N/C"))
    assert S.norm_name("TA0.2/P1.3") == S.norm_name("P1.3/TA0.2")       # a multi-function pin: still any order
    assert S.norm_name("N/CS") != "NC" and S.norm_name("I/O") != "NC" and S.norm_name("NC/FB") != "NC"


def test_n_slash_c_pin_scores_as_kicads_nc():
    ref = [("1", "IN"), ("2", "GND"), ("3", "NC"), ("4", "OUT")]
    res = S.score_symbol([("1", "IN"), ("2", "GND"), ("3", "N/C"), ("4", "OUT")], ref)
    assert res["symbol_names"]["ok"], res
    res = S.score_symbol([("1", "IN"), ("2", "GND"), ("3", "N/CS"), ("4", "OUT")], ref)
    assert not res["symbol_names"]["ok"]                                  # another name is still a miss


def test_an_extra_n_slash_c_pin_is_not_a_wrong_pin():
    ref = [("1", "IN"), ("2", "GND"), ("3", "OUT")]
    assert S.score_symbol(ref + [("4", "N/C")], ref)["symbol_pins"]["ok"]
    assert not S.score_symbol(ref + [("4", "N/CS")], ref)["symbol_pins"]["ok"]


def test_n_slash_c_is_not_one_of_kicads_slashed_names():
    assert not S.one_of("N/C", "FB/NC") and not S.one_of("NC", "N/C")


def _score(ours):
    data, er = R.load_set("kicad-v1"), R.load_errata("kicad-v1")
    case = next(c for c in data["cases"] if c["mpn"] == "AL8860MP")
    ref = R.reference_numbers(case, er, data["references"])
    ref_pins = R.reference_pins(case, er, ours)
    sc = S.score(ref, ref, ours, ref_pins)                               # KiCad's own land: only the symbol is scored
    return sc, R.apply_errata(sc, ours, er.get("AL8860MP"), ref_pins)


def test_al8860mp_with_the_datasheets_names_is_right_without_an_erratum():
    sc, fixed = _score(OURS)
    assert sc["pass"] and not fixed, sc["errors"]
    assert sc["fields"]["symbol_names"]["matched"] == 8                  # all but the exposed pad's EP / GND


def test_al8860mp_with_another_wrong_name_still_fails():
    for wrong in (("9", "VIN"), ("7", "SW"), ("8", "N/C"), ("1", "CTRL")):
        ours = [wrong if n == wrong[0] else (n, s) for n, s in OURS]
        sc, fixed = _score(ours)
        assert not sc["pass"] and not fixed, (wrong, sc["errors"])


def test_al8860mp_with_kicads_names_is_still_right():
    sc, _ = _score([(n, {"7": "NC", "9": "GND"}.get(n, s)) for n, s in OURS])
    assert sc["pass"], sc["errors"]
