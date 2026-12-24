"""KiCad draws all supply pins of a net as one: one pin is shown, the others lie hidden on the same spot. The converter looked for the shown
pin only in the same piece of the drawing. KiCad often keeps them in two (RP2350B: `_1_0` and `_1_1`), and then the others reached Altium
as hidden pins on no net: 297 pins of 35 symbols, 35 supply balls of the memory MT41K256M16TW alone (found 2026-12-24 by converting
all 22,937 symbols of KiCad's library; in every version before).
Plain functions: python3 -m tests.run_all test_stacked_pins_1224"""
from ecadlib import altium_lib as AL, kicad_import as K, messages as M, release_check as RC, sexpr
from tests.fixtures_lite import lite

SIZE = "(effects (font (size 1.27 1.27)))"


def pin(num, name, x, y, turn=90, kind="passive", hide=False):
    return f'(pin {kind} line (at {x} {y} {turn}) (length 2.54) {"(hide yes)" * hide} (name "{name}" {SIZE}) (number "{num}" {SIZE}))'


def written(folder, **pieces):
    """The pins of the .SchLib made from a KiCad symbol; pieces: _1_0="(pin ...)" -> {(part, view, number): record}, its records."""
    subs = "".join(f'(symbol "U{k}" {v})' for k, v in pieces.items())
    chain = [sexpr.parse(f'(symbol "U" (property "Reference" "U") (property "Value" "U") {subs})')]
    AL.write_schlib(folder / "u.SchLib", [K.convert_symbol(chain, "U", None, [], None, [])])
    recs = AL.read_schlib(folder / "u.SchLib")[1][0]["records"]
    return {(r["part"], r["mode"], r["num"]): r for r in recs if r["RECORD"] == "2"}, recs


hidden = lambda r: bool(r["conglomerate"] & 0x04)
place = lambda r: (r["x"], r["y"], r["orient"], r["length"])
SHOWN, UNDER = pin(3, "GND", 0, -15.24, kind="power_in"), pin(11, "GND", 0, -15.24, hide=True)


@lite
def test_a_hidden_pin_is_joined_to_the_shown_one_wherever_kicad_keeps_it(tmp_path):
    for a, b in (("_1_1", "_1_0"), ("_0_1", "_1_1"), ("_1_1", "_0_1"), ("_1_0", "_0_0"), ("_1_1", "_1_1")):
        got, _ = written(tmp_path, **({a: SHOWN + UNDER} if a == b else {a: SHOWN, b: UNDER}))
        gnd, more = got[1, 0, "3"], got[1, 0, "11"]
        assert not hidden(gnd) and not hidden(more), (a, b, "hidden: Altium joins it to nothing")
        assert place(gnd) == place(more) and not more["conglomerate"] & 0x18, (a, b, "on the shown pin, its own name and number not drawn")


@lite
def test_the_same_spot_written_another_way(tmp_path):
    got, _ = written(tmp_path, _1_1=pin(3, "GND", 0, "-15.240"), _1_0=pin(11, "GND", "0.0", "-15.24", hide=True))
    assert not hidden(got[1, 0, "11"])


@lite
def test_a_pin_of_another_gate_or_view_is_no_partner(tmp_path):
    """Gate B's pin at the same place is drawn elsewhere on the sheet, and so is the other view's."""
    got, _ = written(tmp_path, _1_1=UNDER, _2_1=SHOWN)
    assert hidden(got[1, 0, "11"]) and not hidden(got[2, 0, "3"])
    got, _ = written(tmp_path, _1_1=UNDER, _1_2=SHOWN)
    assert hidden(got[1, 0, "11"]) and not hidden(got[1, 1, "3"])


@lite
def test_what_was_right_stays(tmp_path):
    """An unconnected pin stays hidden, and a hidden supply pin with no shown partner stays on the net of its name."""
    got, recs = written(tmp_path, _1_1=SHOWN + pin(5, "NC", 2.54, 0, kind="no_connect", hide=True) + pin(8, "VCC", 0, 15.24, 270, "power_in", hide=True))
    assert hidden(got[1, 0, "5"]) and hidden(got[1, 0, "8"])
    assert [(recs[int(r["OWNERINDEX"])]["num"], r["TEXT"]) for r in recs if r.get("NAME") == "HiddenNetName"] == [("8", "VCC")]


# --------------------------------------------------------------- the release check: parts built by older versions, a library of one's own
def held(folder, types=None, **pieces):
    """What the release check says of hidden pins: [message]."""
    written(folder, **pieces)
    syms = AL.read_schlib(folder / "u.SchLib")[1]
    return RC.hidden_on_no_net(syms, types)


@lite
def test_a_hidden_pin_on_no_net_holds_the_part(tmp_path):
    gate = pin(1, "A", -7.62, 0, 0, "input")
    assert held(tmp_path, _1_1=gate + pin(8, "G", 0, -7.62, hide=True)) == "hidden in the Altium symbol and joined to no net: G (8)"
    many = "".join(pin(n, nm, 0, 7.62, hide=True) for n, nm in (("A8", "VDDQ"), ("C1", "VDDQ"), ("A9", "VSS"), ("C9", "VDDQ")))
    assert held(tmp_path, _1_1=gate + many) == "hidden in the Altium symbol and joined to no net: VDDQ (A8, C1, C9), VSS (A9)"
    for name in ("", "~"):
        assert held(tmp_path, _1_1=gate + pin("MP", name, 2.54, 0, hide=True)) == "hidden in the Altium symbol and joined to no net: unnamed (MP)", name
    said = M.explain("pins: hidden in the Altium symbol and joined to no net: G (8)")
    assert said["code"] == "pins.hidden_pin" and all(w in said["fix"] for w in ("--refresh PART", "part approve", "choose symbol")), said


@lite
def test_a_pin_shown_only_in_the_other_view_is_lost_all_the_same(tmp_path):
    """A sheet shows one view of a part: the normal one or the alternate one."""
    gate, gnd = pin(1, "A", -7.62, 0, 0, "input"), pin(4, "GND", 0, -7.62)
    under = pin(4, "GND", 0, -7.62, hide=True)
    for a, b in ((under, gnd), (gnd, under)):
        assert held(tmp_path, _1_1=gate + a, _1_2=gate + b) == "hidden in the Altium symbol and joined to no net: GND (4)"
    assert not held(tmp_path, _1_1=gate + under, _2_1=gnd, _1_2=gate + under, _2_2=gnd)       # shown in the other gate, in both views


@lite
def test_hidden_pins_that_are_meant_to_be_so_do_not(tmp_path):
    gate = pin(1, "A", -7.62, 0, 0, "input")
    for name in ("NC", "N.C.", "DNC", "NIC", "NC_2"):
        assert not held(tmp_path, _1_1=gate + pin(6, name, 2.54, 0, kind="free", hide=True)), name
    assert not held(tmp_path, _1_1=gate + pin(14, "VCC", 0, 7.62, 270, "power_in", hide=True))              # on the net VCC
    assert not held(tmp_path, {"6": "no_connect"}, _1_1=gate + pin(6, "TEST", 2.54, 0, kind="no_connect", hide=True))   # KiCad's own type
    assert not held(tmp_path, _1_1=gate + pin(4, "GND", 0, -7.62, hide=True), _2_1=pin(4, "GND", 0, -7.62))   # shown in the other gate
