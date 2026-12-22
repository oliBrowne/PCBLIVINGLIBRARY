"""Audit 2026-12-21, DS3 and REL-7: a two-pin LED, diode or polarized capacitor must not be released with its polarity
mark missing or on the wrong pad, or with anode and cathode swapped between the symbol and the land.
Offline, synthetic: python3 -m tests.run_all test_audit_polar_1222"""
import tempfile
from pathlib import Path

from ecadlib import altium_lib as AL, footprint_gen as FG, footprint_rules as FR, librarian as L, messages as M

GOLD = Path(__file__).parent / "fixtures" / "kicad_golden"
r = lambda mn, mx: {"min": mn, "max": mx}
LED = {"name": "LX2835W", "package_type": "chip", "pin_count": 2, "body_length": r(1.9, 2.1), "body_width": r(1.2, 1.4),
       "terminal_length": r(0.2, 0.4)}
KA = {"1": "K", "2": "A"}
# every spelling of (cathode, anode) a sheet may print
SPELT = [("Cathode", "Anode"), ("K", "A"), ("C", "A"), ("Cathode (K)", "Anode (A)"), ("K (cathode)", "A (anode)"), ("LED K", "LED A"),
         ("Cathode 1", "Anode 1"), ("K1", "A1"), ("Cathode (-)", "Anode (+)"), ("Cathode -", "Anode +"), ("CATHODE", "ANODE"),
         ("LED_K", "LED_A"), ("LED-K", "LED-A"), ("1 - Cathode", "2 - Anode"), ("Kathode", "Anode"), ("Cathode mark", "Anode")]


def land(polarized=True, **kw):
    return FG.build(dict(LED, **({} if polarized is None else {"polarized": polarized}), **kw))[0]


def held(text, pins, **kw):
    return [m for lvl, rule, m in FR.check(text, symbol_pins=pins, geometry=False, **kw) if lvl == "error" and
            (rule == "pinmap" or m.startswith(FR.UNMARKED))]


# ------------------------------------------------------------------ the names
def test_the_polarity_is_read_from_the_pin_names():
    for k, a in SPELT:
        assert FR.positive_pin({"1": k, "2": a}) == ("2", "anode"), (k, a)
        assert FR.positive_pin({"1": a, "2": k}) == ("1", "anode"), (k, a)
    for minus, plus in (("-", "+"), ("\u2212", "+"), ("Negative", "Positive"), ("LED-", "LED+"), ("-ve", "+ve"), ("(-)", "(+)")):
        assert FR.positive_pin({"1": minus, "2": plus}) == ("2", "sign"), (minus, plus)


def test_a_name_that_does_not_say_one_end_is_unknown_never_a_guess():
    for name in ("", "1", "NC", "NC / Anode", "Anode/Cathode", "Cathode (+)", "+/-", "VIN+", "D+", "BAT-", "Gate", "AK", "KA", "Shield",
                 "common", "Anode or cathode", "A (gate)", "IN", "~", "K / A", "ANODES?", "A2B", None):
        assert FR.terminal(name) is None, name
    for pins in ({"1": "A1", "2": "A2"}, {"1": "A", "2": "Shield"}, {"1": "C", "2": "E"}, {"1": "A", "2": ""}, {"1": "", "2": ""},
                 {"1": "K", "2": "A", "3": "K"}, {"1": "K"}, {"1": "+5V", "2": "GND"}):
        assert FR.positive_pin(pins) is None, pins


# ------------------------------------------------------------------ DS3: the mark of a land ecadlib drew
def test_the_mark_must_be_at_the_cathode_however_the_names_are_spelt():
    for k, a in SPELT:
        assert not held(land(), {"1": k, "2": a}), (k, a)
        assert held(land(), {"1": a, "2": k}), (k, a)
    assert held(land(), {"1": "+", "2": "-"}, device="diode")
    assert not held(land(), {"1": "-", "2": "+"}, device="diode")


def test_a_polarized_part_on_a_land_with_no_mark_is_held():
    for polarized in (False, None):
        for pins in ({"1": "Cathode", "2": "Anode"}, {"1": "Anode", "2": "Cathode"}, {"1": "+", "2": "-"}):
            got = held(land(polarized), pins)
            assert got and "which end" in got[0], (polarized, pins)
        # a part with no polarity needs none
        for pins in ({"1": "1", "2": "2"}, {"1": "", "2": ""}, {"1": "A1", "2": "A2"}):
            assert not held(land(polarized), pins), pins


def test_a_polarized_capacitors_mark_is_its_plus_end():
    for pins in ({"1": "+", "2": "-"}, {"1": "Anode (+)", "2": "Cathode (-)"}, {"1": "Anode", "2": "Cathode"}):
        assert not held(land(), pins, device="capacitor"), pins
        turned = {"1": pins["2"], "2": pins["1"]}
        assert held(land(), turned, device="capacitor"), turned
    assert FR.polar_device("CAP TANT 10UF 16V 1206") == "capacitor" and FR.polar_device("LED GREEN 0603") == "diode"
    assert FR.polar_device("TVS DIODE, low capacitance") == "diode"
    assert FR.polar_device("LED driver capacitor") is None and FR.polar_device("", None) is None
    # not said to be a capacitor: an anode on the marked pad stays held
    assert held(land(), {"1": "Anode", "2": "Cathode"}, device=None)


# ------------------------------------------------------------------ DS3: KiCad's land, copied under the part's name
def test_kicads_diode_land_keeps_its_convention_under_the_parts_name():
    for ref in ("Diode_SMD:D_SOD-123", "LED_SMD:LED_0603_1608Metric"):
        name = ref.split(":")[1]
        text = (GOLD / f"{name}.kicad_mod").read_text().replace(f'"{name}"', '"ACME-1"', 1)
        for k, a in SPELT:
            assert held(text, {"1": a, "2": k}, land=ref), (ref, k, a)
            assert not held(text, {"1": k, "2": a}, land=ref), (ref, k, a)
        assert not held(text, {"1": "A1", "2": "A2"}, land=ref)
    ref, name = "Capacitor_Tantalum_SMD:CP_EIA-3216-18_Kemet-A", "CP_EIA-3216-18_Kemet-A"
    text = (GOLD / f"{name}.kicad_mod").read_text().replace(f'"{name}"', '"ACME-2"', 1)
    assert not held(text, {"1": "Anode (+)", "2": "Cathode (-)"}, land=ref) and not held(text, {"1": "", "2": ""}, land=ref)
    assert held(text, {"1": "Cathode (-)", "2": "Anode (+)"}, land=ref)


def test_a_diode_on_a_resistors_land_has_no_mark():
    text = (GOLD / "R_0603_1608Metric.kicad_mod").read_text()
    assert held(text, KA) and not held(text, {"1": "", "2": ""})


def release(names, source, text, name="ACME-1", desc="LED GREEN 0603 SMD"):
    """The release check's footprint failures of a part with this symbol and land."""
    from ecadlib import kicad_import as K, release_check as RC
    from tests.test_release_check import PARAMS
    with tempfile.TemporaryDirectory() as d:
        m = Path(d) / "models"
        for s in ("SchLib", "PcbLib", "KiCad"):
            (m / s).mkdir(parents=True)
        fp, tree = K.convert_footprint(text, name)
        K.add_body(fp, tree, None, 0.8)
        AL.write_pcblib(m / "PcbLib" / f"{name}.PcbLib", [fp])
        (m / "KiCad" / f"{name}.kicad_mod").write_text(text)
        AL.write_schlib(m / "SchLib" / "S.SchLib", [AL.ic_symbol("S", [
            {"num": k, "name": v, "type": "passive", "side": "left"} for k, v in names.items()], footprint=name)])
        item = {"name": name, "folder": "Components", "description": desc, "comment": name, "parameters": [dict(p) for p in PARAMS],
                "cleared": [], "symbol": {"ref": "S", "file": "models/SchLib/S.SchLib"}, "status": "ready",
                "footprint": {"ref": name, "file": f"models/PcbLib/{name}.PcbLib", "kicad_mod": f"models/KiCad/{name}.kicad_mod"},
                "source": {"symbol": "datasheet:x", "footprint": source}}
        fails, _, _ = RC.check_item(item, d)
        return [msg for rule, msg in fails if rule == "footprint" and M.explain(f"{rule}: {msg}")["code"] == "footprint.polarity"]


def test_the_release_check_holds_each_wrong_polarity():
    gold = lambda n: (GOLD / f"{n}.kicad_mod").read_text().replace(f'"{n}"', '"ACME-1"', 1)
    ak = {"1": "Anode (A)", "2": "Cathode (K)"}
    ka = {"1": "Cathode (K)", "2": "Anode (A)"}
    for src in ("kicad:LED_SMD:LED_0603_1608Metric", "standard:LED_SMD:LED_0603_1608Metric"):
        assert release(ak, src, gold("LED_0603_1608Metric")) and not release(ka, src, gold("LED_0603_1608Metric"))
    for pins, text, bad in ((ak, land(name="ACME-1"), True), (ka, land(name="ACME-1"), False), (ka, land(None, name="ACME-1"), True)):
        assert bool(release(pins, "datasheet:x", text)) is bad, (pins, bad)
    plain = gold("R_0603_1608Metric")
    assert release(ka, "kicad:Resistor_SMD:R_0603_1608Metric", plain)
    # a person's own land with no mark, under a symbol that is not from their library: nothing pairs the two (the audit of
    # 2026-12-21 holds it, as any land with no known end; until the two were joined it was a warning here)
    assert release(ka, "local:my.pretty", plain)


# ------------------------------------------------------------------ REL-7: KiCad's symbol over the read's land
def read(one, two, polarized=True):
    return {"spec": {"polarized": polarized}, "symbol": {"pins": [{"num": "1", "name": one}, {"num": "2", "name": two}]}}


def test_a_sheet_that_numbers_the_anode_1_does_not_go_out_under_kicads_led():
    led, cap = {"source": "kicad:Device:LED"}, {"source": "kicad:Device:C_Polarized"}
    for k, a in SPELT + [("-", "+")]:
        for pins in (KA, None):                                      # the symbol's own pins, or its KiCad name alone
            assert "backwards" in L.polarity_unmarked(led, read(a, k), ["footprint"], pins), (k, a)
            assert L.polarity_unmarked(led, read(k, a), ["footprint"], pins) is None, (k, a)
    blank = {"1": "", "2": ""}
    assert L.polarity_unmarked(cap, read("+", "-"), ["footprint"], blank) is None
    assert L.polarity_unmarked(cap, read("Anode", "Cathode"), ["footprint"], blank) is None
    assert "backwards" in L.polarity_unmarked(cap, read("-", "+"), ["footprint"], blank)
    # a KiCad symbol of any name whose pins say which is which
    assert "backwards" in L.polarity_unmarked({"source": "standard:D_Schottky"}, read("Anode", "Cathode"), ["footprint"], KA)


def test_a_read_that_names_no_end_or_draws_no_mark_does_not_release_a_polarized_symbol():
    led = {"source": "kicad:Device:LED"}
    for one, two in (("1", "2"), ("", ""), ("A1", "A2"), ("Anode", "NC")):
        assert "does not name" in L.polarity_unmarked(led, read(one, two), ["footprint"], KA), (one, two)
    assert "no polarity mark" in L.polarity_unmarked(led, read("K", "A", None), ["footprint"], KA)
    # no polarity in the symbol: nothing asked of the read
    for src, pins in (("kicad:Device:R", {"1": "", "2": ""}), ("standard:D_TVS_Bidirectional", {"1": "A1", "2": "A2"})):
        assert L.polarity_unmarked({"source": src}, read("1", "2", None), ["footprint"], pins) is None, src
    assert L.polarity_unmarked(led, read("A", "K"), ["footprint", "symbol"], KA) is None     # the release check's to judge


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit_polar_1222"]))
