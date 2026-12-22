"""Independent review 2026-12-22, area land: a battery's or buzzer's + against its land, a DFN read turned on a long land,
a header's numbering proved by a table, a crystal or a terminal block counted from another end, P / N names, and wrong
drilled lands, pitches, table numbers, power packages and bottom views. Each with the wrong reads it must still refuse.
Offline, synthetic: python3 -m tests.run_all test_review2_land_1222"""
from ecadlib import crosscheck as CC, datasheet as D, footprint_rules as FR, librarian as L, search_land as SL, stdparts as SP
from tests.test_audit_polar_1222 import held, land as led

r = lambda v: {"min": v - 0.05, "nom": v, "max": v + 0.05}


def mod(pads, marks=(), court=(-6, -4, 6, 4), name="X", tht=False, tags=""):
    """A .kicad_mod: pads (number, x, y, w, h), '+' texts on the silkscreen, a courtyard box."""
    how = "thru_hole rect" if tht else "smd rect"
    layers, drill = ('"*.Cu" "*.Mask"', "(drill 1)") if tht else ('"F.Cu" "F.Mask" "F.Paste"', "")
    p = "".join(f'(pad "{n}" {how} (at {x} {y}) (size {w} {h}) {drill} (layers {layers}))' for n, x, y, w, h in pads)
    m = "".join(f'(fp_text user "+" (at {x} {y}) (layer "F.SilkS"))' for x, y in marks)
    x0, y0, x1, y1 = court
    return (f'(footprint "{name}" (layer "F.Cu") (tags "{tags}") {m} {p} '
            f'(fp_rect (start {x0} {y0}) (end {x1} {y1}) (layer "F.CrtYd")))')


TWO = [("1", -5, 0, 2, 2), ("2", 5, 0, 2, 2)]
COIN = [("1", -8, 0, 2, 3), ("1", 8, 0, 2, 3), ("2", 0, 0, 8, 8)]                    # two tabs of the can, its face
PLUS = [("+", "-"), ("POS", "NEG"), ("V+", "V-"), ("BAT+", "BAT-"), ("+V", "-V"), ("B+", "B\u2212"), ("VBAT", "GND"),
        ("Positive terminal", "Negative terminal"), ("VCC", "GND"), ("+VE", "-VE")]


# ------------------------------------------------------------------ 1: batteries and buzzers
def test_a_battery_or_buzzer_symbol_the_wrong_way_round_is_held():
    for ref in ("Battery:BatteryHolder_AB_1", "Buzzer_Beeper:Buzzer_AB_2", "Battery:Battery_AB_CR1"):
        for marks in ((), [(-8, 0)]):
            text = mod(TWO, marks)
            for p, m in PLUS:
                assert not held(text, {"1": p, "2": m}, land=ref), (ref, p, m)
                assert held(text, {"1": m, "2": p}, land=ref), (ref, p, m)
            assert not held(text, {"1": "1", "2": "2"}, land=ref) and not held(text, {"1": "", "2": ""}, land=ref)


def test_the_lands_own_plus_mark_comes_before_the_library_habit():
    at2 = mod(TWO, [(8, 0)])
    assert held(at2, {"1": "+", "2": "-"}, land="Buzzer_Beeper:Buzzer_AB_3")
    assert not held(at2, {"1": "-", "2": "+"}, land="Buzzer_Beeper:Buzzer_AB_3")
    assert held(at2, {"1": "+", "2": "-"}, land="Sensor:X") and not held(mod(TWO), {"1": "-", "2": "+"}, land="Sensor:X")
    cells = mod(TWO, [(-8, 0), (1, 0), (-1, 0)])                                    # a + a cell: the one by the pad counts
    assert held(cells, {"1": "-", "2": "+"}, land="Battery:BatteryHolder_AB_2x")


def test_a_holder_with_tabs_or_a_mounting_pin_is_compared_too():
    ref = "Battery:BatteryHolder_AB_4"
    assert held(mod(COIN), {"1": "-", "2": "+"}, land=ref) and not held(mod(COIN), {"1": "+", "2": "-"}, land=ref)
    three = TWO + [("3", 0, 6, 2, 2)]
    for extra in ("+", "NC", "", "TAB"):
        assert not held(mod(three), {"1": "+", "2": "-", "3": extra}, land=ref), extra
    for bad in ({"1": "-", "2": "+", "3": "+"}, {"1": "NC", "2": "+", "3": "-"}, {"1": "GND", "2": "V+", "3": "NC"}):
        assert held(mod(three), bad, land=ref), bad


def test_a_rails_name_does_not_say_which_end_a_diodes_is_but_an_leds():
    text = mod(TWO)
    assert held(text, {"1": "V+", "2": "V-"}, land="LED_SMD:LED_0603", device="diode")
    for one, two in (("V+", "V-"), ("V-", "V+")):                    # a zener's cathode is V+, another diode's anode: a
        said = held(text, {"1": one, "2": two}, land="Diode_SMD:D_SMA", device="diode")        # person says which it is
        assert "does not say which end of a diode each is" in said[0], (one, two, said)
    assert held(text, {"1": "V-", "2": "V+"}, land="Capacitor_SMD:CP_Elec_6.3x7.7")
    assert held(led(False), {"1": "V+", "2": "V-"}) and FR.terminal("V+") is None


# ------------------------------------------------------------------ 6 and 7: P / N, and words for a polar part
def test_p_and_n_are_a_diodes_anode_and_cathode():
    assert held(led(), {"1": "P", "2": "N"}, device="diode") and not held(led(), {"1": "N", "2": "P"}, device="diode")
    assert held(led(False), {"1": "N", "2": "P"}, device="diode")
    assert not held(led(), {"1": "P", "2": "N"}) and not held(led(), {"1": "P", "2": "N"}, device="capacitor")
    for said in ("IR EMITTER 940NM", "EMITTER IR 850NM SMD", "IRED 940nm", "VCSEL 850NM", "RECT 1A 400V SMA", "TRANSIENT SUPPRESSOR"):
        assert FR.polar_device(said) == "diode", said
    assert FR.polar_device("INFRARED FILTER") is None and FR.polar_device("EMITTER RESISTOR") is None


def test_the_words_of_a_polar_part_stop_two_pads_standing_for_each_other():
    polar = lambda d: CC.polar_part({"part": "X", "search_description": d}, {"spec": {}, "symbol": {}})
    for d in ("IR EMITTER 940NM", "IRED 940nm", "VCSEL 850NM", "COIN CELL HOLDER 2032", "ELECTRET 2V", "RECT 1A 400V SMA",
              "SUPPRESSOR 5V SMA", "EDLC 0.1F", "ZENR 5V", "SOLAR CELL 2V", "CURRENT REGULATOR 20mA SOD123"):
        assert polar(d), d
    for d in ("RES 10K 0402", "IND 10UH SMD", "FUSE 2A 1206", "BUZZER PIEZO 3V", "CRYSTAL 16MHZ", "CORRECT CANCELLED DIRECT"):
        assert not polar(d), d


# ------------------------------------------------------------------ 2: which way round a DFN's body lies
def dfn(across, along, n=4):
    return CC.critical({"name": "X", "package_type": "qfn", "pin_count": 2 * n, "pitch": 0.5, "body_length": r(across),
                        "body_width": r(along), "terminal_length": r(0.35), "terminal_width": r(0.2), "height_max": 0.8,
                        "pins_left_right": n, "pins_top_bottom": 0})


def rows(across, ext, under, n=4):
    """The land of a body that wide: each pad from `under` inside its edge to `ext` outside it."""
    ln, c = ext + under, across / 2 + (ext - under) / 2
    return {"pad_layout": [(str(i + 1), -c, (i - (n - 1) / 2) * 0.5, ln, 0.25) for i in range(n)] +
                          [(str(2 * n - i), c, (i - (n - 1) / 2) * 0.5, ln, 0.25) for i in range(n)]}


def test_a_turned_body_is_never_called_right_on_a_long_land():
    for true, other in ((2.0, 3.0), (3.0, 2.0), (1.5, 2.0), (2.0, 1.5), (2.5, 3.0), (3.0, 2.5), (2.0, 2.5)):
        n = 3 if min(true, other) < 2 else 4
        for ext in (-0.1, 0, 0.1, 0.3, 0.5, 0.61, 0.65, 0.7, 0.8, 1.0, 1.1):
            for under in (0.2, 0.35, 0.5):
                assert CC.land_turn(dfn(other, true, n), rows(true, ext, under, n)) is not True, (true, other, ext, under)
    assert CC.land_turn(dfn(2.0, 3.0), rows(2.0, 0.3, 0.35)) is True                  # the land ends inside a 3.0 body
    assert CC.land_turn(dfn(3.0, 2.0), rows(3.0, 0.4, 0.4)) is True                   # ... and lies outside a 2.0 one
    assert CC.land_turn(dfn(3.0, 2.0), rows(2.0, 0.2, 0.35)) is False


# ------------------------------------------------------------------ 3: a two-row header's numbering
run = lambda *cells: [(x, y, t, h) for x, y, t, *k in cells for h in (k or [7])]
RING = run((100, 500, "1"), (120, 500, "2"), (140, 500, "3"), (160, 500, "4"), (180, 500, "5"), (180, 480, "6"), (100, 480, "10"))
ACROSS = run(*[(100 + 20 * (i // 2), 500 - 20 * (i % 2), str(i + 1)) for i in range(10)])


def test_only_one_drawing_with_1_2_3_and_the_last_pin_shows_the_numbering():
    O = SL.odd_even
    assert O([(1, ACROSS)], 10) and O([(1, [(y, x, t, h) for x, y, t, h in ACROSS])], 10)
    assert O([(1, run((100, 500, "1"), (100, 480, "2"), (220, 480, "End")))], 10)      # a drawing's label for the last pin
    table = run((100, 300, "1"), (100, 290, "2"), (200, 290, "10"))
    column = run(*[(100, 300 - 10 * i, str(i + 1)) for i in range(10)], (200, 290, "10"), (200, 300, "3"))
    grown = [(x, y, t, 12 if t == "10" else h) for x, y, t, h in ACROSS]
    for runs in (table, RING + table, column, RING + column, RING, [c for c in ACROSS if c[2] != "3"], [c for c in ACROSS if c[2] != "10"],
                 grown, run((100, 300, "1"), (160, 300, "SMD"), (100, 290, "2"), (160, 290, "THT"), (200, 290, "End")),
                 run((100, 300, "1"), (160, 300, "Start"), (100, 290, "2"), (200, 290, "End"))):
        assert not O([(1, runs)], 10), runs
    assert not O([(1, ACROSS)], 12) and not O([(1, ACROSS), (2, RING)], 10)


# ------------------------------------------------------------------ 4 and 5: a land counted from another corner or end
def agreed(built, ref, kicad):
    got = L.series_land_check({"status": "self-checked", "checks": []}, built, [(ref, kicad, "named after the MPN's series")])
    return bool(got)


def test_a_crystal_numbered_from_the_next_corner_is_no_agreement_whatever_named_the_land():
    at = [(-0.7, 0.55), (0.7, 0.55), (0.7, -0.55), (-0.7, -0.55)]
    xtal = lambda k: mod([(str((i + k) % 4 + 1), x, y, 0.9, 0.8) for i, (x, y) in enumerate(at)], court=(-1.4, -1.2, 1.4, 1.2))
    for ref in ("Crystal:Crystal_SMD_AB_X1-4Pin_2.0x1.6mm", "Oscillator:Oscillator_SMD_AB_X2-4Pin_2.0x1.6mm"):
        assert agreed(xtal(0), ref, xtal(0)) and agreed(xtal(2), ref, xtal(0))      # half round: the same part
        assert not agreed(xtal(1), ref, xtal(0)) and not agreed(xtal(3), ref, xtal(0)), ref


def test_a_row_counted_from_the_other_end_is_no_agreement_unless_the_housing_tells():
    row = lambda nums, y0, y1: mod([(n, 2.54 * i, 0, 1.8, 1.8) for i, n in enumerate(nums)], court=(-2, y0, 7.1, y1), tht=True)
    for ref in ("TerminalBlock_TE-Connectivity:TerminalBlock_AB_3", "Connector_Molex:Molex_AB_1x03"):
        near = row("123", -3.0, 3.25)                                                # its middle 0.13 mm off the pins
        assert not agreed(row("321", -3.0, 3.25), ref, near) and not agreed(near, ref, near), ref
        far = row("123", -2.0, 6.0)
        assert agreed(far, ref, far) and not agreed(row("321", -2.0, 6.0), ref, far), ref
    pins = row("123", -1.8, 1.8)
    assert agreed(row("321", -1.8, 1.8), "Connector_PinHeader_2.54mm:PinHeader_1x03", pins)   # bare pins: the part turned


# ------------------------------------------------------------------ what the reviewers left: planted wrong lands
def test_other_holes_than_the_packages_are_refused():
    for name in ("TO-247-3_Vertical", "TO-220-3_Vertical", "TO-92_Inline", "DIP-8_W7.62mm", "D_DO-41_SOD81_P10.16mm_Horizontal"):
        ref = SP.build(name)[1]["pads"]
        plant = lambda f: [dict(p, **f(i, p)) for i, p in enumerate(ref)]            # noqa: B023
        assert D._same_holes(ref, ref) or name == "TO-92_Inline"                     # (KiCad's own ring there is 0.15 mm)
        for k, bad in enumerate((plant(lambda i, p: {"x": p["x"] * 1.1, "y": p["y"] * 1.1}), plant(lambda i, p: {"x": p["x"] * 2, "y": p["y"] * 2}),
                                 plant(lambda i, p: {"drill": (p["drill"][0] - 0.2,) * 2}), plant(lambda i, p: {"drill": None}),
                                 plant(lambda i, p: {"w": p["drill"][0] + 0.2, "h": p["drill"][0] + 0.2}),
                                 plant(lambda i, p: {"x": p["x"] + (0.3 if i == 1 else 0)}), ref[:-1])):
            assert not D._same_holes(ref, bad), (name, k)


def test_a_drilled_pitch_is_the_step_to_the_next_pin():
    def lines(row, n, read):
        out = []
        D.sanity({"name": "X", "package_type": "custom", "pin_count": n, "pitch": read, "pad_table": {
            "unit": "mm", "origin": "pin1", "default_pad": {"type": "tht", "shape": "circle", "d": 2.4, "drill": 1.2},
            "arrays": [{"count": n, "x": 0, "y": 0, "dx": row, "dy": 0}]}}, out)
        return [x for x in out if x.startswith("pitch:")]
    for row, n in ((5.44, 3), (2.54, 5), (3.81, 4), (5.08, 3), (7.62, 2)):
        assert not lines(row, n, row)
        for k in (2, 3, 10):
            assert row * k <= 5 or lines(row, n, row * k), (row, n, k)


def test_a_big_dimension_a_quarter_millimetre_off_its_table_fails_the_read():
    def lines(read, unit="mm"):
        out = []
        D.table_check({"package_type": "gullwing", "lead_span": {"label": "E", "min": None, "nom": read, "max": None, "unit": unit, "page": 1}},
                      [{"page": 1, "unit": "mm", "rows": {"E": {"min": None, "nom": 6.4, "max": None, "span": False}}}], 0, out)
        return out
    assert not lines(6.4) and not lines(0.252, "inch")
    for wrong in (6.0, 6.1, 6.7, 6.85, 12.8):
        assert any("implausible" in x for x in lines(wrong)), wrong
    assert lines(6.45) and "implausible" not in lines(6.45)[0]                       # a rounding is a line to read


def test_a_power_package_needs_the_whole_names_of_one_mosfet():
    pk, one = "PowerPAK\u00ae SO-8", "PowerPAK_SO-8_Single"
    fits = lambda q: L.powerpak_so8_fits(pk, pk, one, [(str(i + 1), x) for i, x in enumerate(q)])
    assert fits(("S", "S", "S", "G", "D")) and fits(("Source", "Source", "Source", "Gate", "Drain"))
    for q in (("SW", "SW", "SW", "GND", "D"), ("S", "S", "S", "GND", "D"), ("SENSE", "S", "S", "G", "D"), ("S1", "S1", "S1", "G1", "D1"),
              ("S", "S", "S", "G", "DNC"), ("SDA", "SCL", "S", "GPIO", "DIN"), ("D", "D", "D", "G", "S"), ("G", "S", "S", "S", "D")):
        assert not fits(q), q


def test_a_bottom_view_is_known_however_the_sheet_says_it():
    B = L.BOTTOM_VIEW
    for t in ("BOTTOM VIEW", "Bottom-side view", "Btm view", "BACK VIEW", "Rear View", "VIEW FROM BOTTOM", "viewed from the bottom",
              "Viewed from the underside", "Solder side view", "view from solder side", "VIEW OF BOTTOM", "seen from below",
              "View: bottom", "TERMINAL SIDE VIEW", "looking from the back", "Top, Side, and Bottom views"):
        assert B.search(t), t
    for t in ("TOP VIEW", "SIDE VIEW", "view from the top", "component side view", "bottom side pads", "review of below limits"):
        assert not B.search(t), t


def test_a_pdf_with_no_text_cannot_say_its_drawing_is_the_top_view():
    from tests.test_audit_land_1222 import POWER3, ROW, land, make_pdf
    ask = lambda pads, text: L.mirror_doubt({"spec": land(pads)}, {"data": make_pdf([text])})
    assert "no text" in ask(ROW, "") and ask(ROW, "Land pattern") is None and ask(POWER3, "") is None
