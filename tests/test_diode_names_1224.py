"""KiCad's BAV99 calls pin 1 "K" and pin 2 "A", hides both names and draws pin 1 to an anode and pin 2 to a cathode, as the maker's sheet
has it; its one-way TVS diodes call the cathode A1 (found 2026-12-24 by holding 305 released parts against their datasheets).
The pins get the names the drawing shows, in the Altium library, the KiCad one and every check.
Plain functions: python3 -m tests.run_all test_diode_names_1224"""
import contextlib

from ecadlib import altium_lib as AL, diode_names as D, kicad_export as X, kicad_import as K, sexpr
from tests.fixtures_lite import lite

SIZE = "(effects (font (size 1.27 1.27)))"


def line(*pts, closed=False):
    pts = pts + pts[:1] * closed
    return "(polyline (pts " + " ".join(f"(xy {x} {y})" for x, y in pts) + ") (stroke (width 0.2) (type default)) (fill (type none)))"


def pin(number, name, x, y, turn, length=2.54):
    return f'(pin passive line (at {x} {y} {turn}) (length {length}) (name "{name}" {SIZE}) (number "{number}" {SIZE}))'


def symbol(name, *units, extends=""):
    """The text of a .kicad_sym file; units: one list of drawing items each, the first for all units when there are several."""
    first = 0 if len(units) > 1 else 1
    body = f'(extends "{extends}")' if extends else "(pin_names (hide yes))"
    subs = "".join(f'(symbol "{name}_{k + first}_1" {" ".join(items)})' for k, items in enumerate(units))
    return f'(kicad_symbol_lib (version 20251024) (generator "x") (symbol "{name}" {body} (property "Reference" "D") (property "Value" "{name}") {subs}))'


def diode(x, y=0, way=1):
    """A triangle with a bar at its tip, 2.54 mm long, its base's middle at (x, y); way -1: it points to the left."""
    tip = x + 2.54 * way
    return [line((x, y + 1.27), (tip, y), (x, y - 1.27), closed=True), line((tip, y - 1.27), (tip, y + 1.27))]


# KiCad's own drawing: one line through both diodes, a dot and a pin below the middle
BAV99 = symbol("BAV99", [line((-5.08, 0), (5.08, 0)), *diode(-3.81), *diode(1.27), line((0, 0), (0, -2.54)),
                         pin(1, "K", -7.62, 0, 0), pin(2, "A", 7.62, 0, 180), pin(3, "K", 0, -5.08, 90)])
# ... whose names are right; the pins' lines end inside the triangles
BAT54S = symbol("BAT54S", [line((-4.445, 1.27), (-4.445, -1.27), (-2.54, 0), closed=True), line((-3.81, 0), (-1.27, 0)), line((-2.54, -1.27), (-2.54, 1.27)),
                           line((-1.905, 0), (1.905, 0)), line((1.27, 0), (3.81, 0)), line((1.905, 1.27), (1.905, -1.27), (3.81, 0), closed=True),
                           line((3.81, -1.27), (3.81, 1.27)), pin(1, "A", -7.62, 0, 0, 3.81), pin(2, "K", 7.62, 0, 180, 3.81), pin(3, "COM", 0, -5.08, 90, 5.08)])
SM6T = symbol("SM6T6V8A", [line((-0.762, 1.27), (-1.27, 1.27), (-1.27, -1.27)), line((1.27, 1.27), (1.27, -1.27), (-1.27, 0), closed=True),
                           pin(1, "A1", -3.81, 0, 0), pin(2, "A2", 3.81, 0, 180)])
SMAJ = symbol("SMAJ5.0A", extends="SM6T6V8A")
# a trigger diode: two triangles against each other, each pin an anode of one and the cathode of the other
DB3 = symbol("DB3", [line((-1.27, 2.54), (-1.27, 0), (1.27, 1.27), closed=True), line((-1.27, 0), (-1.27, -2.54)), line((1.27, 2.54), (1.27, 0)),
                     line((1.27, 0), (1.27, -2.54), (-1.27, -1.27), closed=True), pin(1, "K", -3.81, 0, 0), pin(2, "A", 3.81, 0, 180)])
# a USB protector whose A and B are data lines
SN65220 = symbol("SN65220", [*diode(0, 0, -1), pin(6, "A", -5.08, 0, 0), pin(2, "GND", 2.54, 0, 180), pin(4, "B", 0, 5.08, 270)])
LIBRARY = {"BAV99": BAV99, "BAT54S": BAT54S, "SM6T6V8A": SM6T, "SMAJ5.0A": SMAJ, "DB3": DB3, "SN65220": SN65220}


def names(chain):
    return {str(sexpr.first(p, "number")[1]): str(sexpr.first(p, "name")[1]) for u in sexpr.find(chain[-1], "symbol") for p in sexpr.find(u, "pin")}


@contextlib.contextmanager
def kicads_library():
    was = K.fetch
    K.fetch = lambda http, repo, path: LIBRARY.get(path.rpartition("/")[2][:-len(".kicad_sym")])
    try:
        yield
    finally:
        K.fetch = was


def load(name, notes=None, **how):
    with kicads_library():
        return K.load_symbol(f"Diode:{name}", None, notes=notes, **how)[0]


def test_the_names_are_those_of_the_drawing():
    notes = []
    chain = load("BAV99", notes)
    assert names(chain) == {"1": "A", "2": "K", "3": "COM"}
    assert notes == ["Diode:BAV99: pins named as KiCad draws them: 1 A (its file says K), 2 K (its file says A), 3 COM (its file says K)"], notes
    altium = K.convert_symbol(chain, "BAV99LT1G", "SOT-23")
    assert {p[1]["num"]: (p[1]["name"], p[1]["show_name"]) for p in altium["prims"] if p[0] == "pin"} == \
        {"1": ("A", False), "2": ("K", False), "3": ("COM", False)}
    assert '(name "K"' in sexpr.dumps(load("BAV99", keep_quotes=True)[-1]) and '(name "COM"' in sexpr.dumps(load("BAV99", keep_quotes=True)[-1])


def test_a_one_way_tvs_and_the_symbols_derived_from_it():
    for name in ("SM6T6V8A", "SMAJ5.0A"):
        notes = []
        assert names(load(name, notes)) == {"1": "K", "2": "A"} and len(notes) == 1, (name, notes)


def test_names_that_are_right_or_say_nothing_of_a_diode_stay():
    for name in ("BAT54S", "DB3", "SN65220"):
        notes, file = [], sexpr.parse(LIBRARY[name])
        assert names(load(name, notes)) == names([sexpr.first(file, "symbol")]) and not notes, name


@lite
def test_a_symbol_from_a_file_is_somebodys_own(tmp_path):
    (tmp_path / "Mine.kicad_sym").write_text(BAV99, encoding="utf-8")
    assert names(K.load_symbol(f"{tmp_path}/Mine.kicad_sym:BAV99", None)[0]) == {"1": "K", "2": "A", "3": "K"}


@lite
def test_a_part_released_with_the_old_names_goes_to_kicad_as_it_was_released(tmp_path):
    """The names of a released part change through change control only; the export must neither change them nor warn."""
    for as_filed, want in ((True, {"1": "K", "2": "A", "3": "K"}), (False, {"1": "A", "2": "K", "3": "COM"})):
        folder = tmp_path / str(as_filed)
        folder.mkdir()
        AL.write_schlib(folder / "BAV99.SchLib", [K.convert_symbol(load("BAV99", as_filed=as_filed), "BAV99")])
        item = {"name": "BAV99", "source": {"symbol": "kicad:Diode:BAV99"}, "symbol": {"file": "BAV99.SchLib", "ref": "BAV99"}, "footprint": {}}
        with kicads_library():
            symbol, how = X.load_symbol(item, folder, None, [], "BAV99", [], warnings=(warnings := []))
        assert names([symbol]) == want and not warnings and "reused" in how, (as_filed, names([symbol]), how, warnings)


def changed(*units):
    return D.name_as_drawn(sexpr.first(sexpr.parse(symbol("X", *units)), "symbol"))


def test_what_a_drawing_must_have_to_change_a_name():
    ends = [pin(1, "K", -5.08, 0, 0), pin(2, "A", 5.08, 0, 180)]
    wires = [line((-2.54, 0), (-1.27, 0)), line((1.27, 0), (2.54, 0))]
    assert changed([*diode(-1.27), *wires, *ends]) == [("1", "K", "A"), ("2", "A", "K")]
    assert not changed([*diode(1.27, 0, -1), *wires, *ends])                                      # drawn as named
    assert not changed([diode(-1.27)[0], *wires, *ends])                                          # a triangle without a bar: a buffer
    assert not changed([*diode(-1.27), *wires, *ends, line((-2.54, 0), (-2.54, 5), (2.54, 5), (2.54, 0))])      # both ends joined
    assert not changed([*diode(-1.27), *diode(-1.27, 5.08), *wires, *ends])                       # a second diode no pin goes to
    # KiCad's photo diodes: two sides of the triangle, its base a line of its own; and a triangle without one is none
    sides, base = line((-1.27, 1.27), (1.27, 0), (-1.27, -1.27)), line((-1.27, 1.27), (-1.27, -1.27))
    assert changed([sides, base, diode(-1.27)[1], *wires, *ends]) == [("1", "K", "A"), ("2", "A", "K")]
    assert not changed([sides, diode(-1.27)[1], *wires, *ends])
    # the whole drawing in the parts for every unit, half of it in either (KiCad's double Zener diodes)
    chain = sexpr.first(sexpr.parse(symbol("X", [diode(-1.27)[1]], [diode(-1.27)[0], *wires, *ends]).replace('"X_1_1"', '"X_0_0"')), "symbol")
    assert [str(u[1]) for u in sexpr.find(chain, "symbol")] == ["X_0_1", "X_0_0"] and D.name_as_drawn(chain) == [("1", "K", "A"), ("2", "A", "K")]
    # two diodes in two units, the common pin in both
    split = [], [*diode(-1.27), *wires, pin(1, "K", -5.08, 0, 0), pin(2, "K", 5.08, 0, 180)], [*diode(-1.27), *wires, pin(2, "K", -5.08, 0, 0), pin(3, "K", 5.08, 0, 180)]
    assert changed(*split) == [("1", "K", "A"), ("2", "K", "COM")]
