"""2026-12-23: a common-mode choke named only by its part number took the two-pin inductor symbol, and its own symbol
then went into the file every plain inductor shares (4 chokes of the 998-part list)."""
from ecadlib import librarian as LB, stdparts as SP


def _item(folder, mpn, desc="", value="", ref="Inductor", comment="=Value"):
    return {"name": mpn, "folder": folder, "description": desc, "comment": comment, "symbol": {"ref": ref},
            "footprint": {"ref": "", "kicad": ""},
            "parameters": [{"name": "Manufacturer Part Number", "value": mpn}, {"name": "Value", "value": value}]}


def test_a_choke_only_the_part_search_calls_one_is_no_two_pin_inductor():
    """DLW21SN900SQ2L on a BOM line with nothing but its number: DigiKey's 'CMC 330MA 2LN 90 OHM SMD' says four pads."""
    it = _item("Passives/Inductors", "DLW21SN900SQ2L")
    assert LB.passive_kind(it, {}, "CMC 330MA 2LN 90 OHM SMD") is None
    assert LB.passive_kind(it, {}, "FIXED IND 4.7UH 1.2A 80 MOHM SMD") == "L"
    r = SP.resolve("L", "", "", "DLW21SN900SQ2L", search="CMC 330MA 2LN 90 OHM SMD")
    assert not r.get("symbol"), r


def test_a_part_with_its_own_pins_never_takes_the_shared_symbol_file():
    a, b, ind = (_item("Passives/Inductors", m) for m in ("DLW21SN900SQ2L", "744231091", "SRN4018-4R7M"))
    assert LB.own_symbol_ref(a, {}, "CMC 330MA 2LN 90 OHM SMD") == a["symbol"]["ref"] == "DLW21SN900SQ2L"
    assert LB.own_symbol_ref(b, {}, "CMC 370MA 2LN 90 OHM SMD") == "744231091"
    assert LB.own_symbol_ref(ind, {}, "FIXED IND 4.7UH 1.2A 80 MOHM SMD") == "Inductor"
    assert a["comment"] == "DLW21SN900SQ2L" and ind["comment"] == "=Value"      # no Value to show: its number
    v = _item("Passives/Inductors", "744232601", value="90R")
    LB.own_symbol_ref(v, {}, "CMC 330MA 2LN 90 OHM SMD")
    assert v["comment"] == "=Value"
    assert LB.own_symbol_ref(a, {}, "CMC 330MA 2LN 90 OHM SMD") == "DLW21SN900SQ2L"      # every run, the same


def test_t_1_3_4_is_a_lamp_size_not_four_terminals():
    assert SP.multi_terminal("LED RED CLEAR T-1 3/4 T/H") is None
    for t in ("4T shunt 1mOhm", "RES 4-T 1m 2512", "shunt 4 T"):
        assert SP.multi_terminal(t), t
