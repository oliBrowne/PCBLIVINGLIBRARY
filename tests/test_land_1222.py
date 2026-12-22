"""The land checks after a datasheet read, 2026-12-22: what the 155 diagnosed held parts showed. Each fix with the wrong
reads it must still refuse. Synthetic data only."""
import copy

from ecadlib import altium_lib as AL, datasheet as D, ds_route as DR, holds as H, librarian as L, parity as P, stdparts as SP
from ecadlib.holds import TOO_FAR
from tests.fixtures_lite import scratch


# ------------------------------------------------------------ a body turned under its pads
def _qfn(name, x, y, lr=4, tb=3, **more):
    return dict({"name": name, "package_type": "qfn", "pin_count": 2 * (lr + tb), "pitch": 0.5, "pins_left_right": lr,
                 "pins_top_bottom": tb, "body_length": {"min": x - .1, "nom": x, "max": x + .1},
                 "body_width": {"min": y - .1, "nom": y, "max": y + .1}, "terminal_length": {"nom": 0.475},
                 "terminal_width": {"nom": 0.25}}, **more)


def _turned(spec):
    out = []
    info = D.self_check(spec, {"pins": []}, out)
    assert not [r for r in out if "which side the drawing" in r]                # (never a fault of the read by itself)
    return [r for r in info if "which side the drawing" in r]


def test_a_body_copied_by_the_drawings_letters_and_so_turned_under_its_pads_waits_for_another_source():
    from ecadlib import crosscheck as CC
    for s in (_qfn("LGA-14_3x2.5mm_P0.5mm", 2.5, 3.0), _qfn("DFN-8_2x3mm_P0.5mm", 3.0, 2.0, 4, 0)):
        # said, not refused: a maker's own title may put the sides the other way round (LTC2942-1's '2mm x 3mm')
        assert len(_turned(s)) == 1
        assert "body_axes" in CC.build_fields(s), s["name"]                     # what holds it until the land is compared


def test_a_body_the_way_its_name_states_it_or_square_or_on_the_makers_land_is_not():
    assert not _turned(_qfn("LGA-14_3x2.5mm_P0.5mm", 3.0, 2.5))
    assert not _turned(_qfn("QFN-14_3x3mm_P0.5mm", 3.0, 3.0))
    assert not _turned(_qfn("QFN-14_3.0x3.1mm_P0.5mm", 3.1, 3.0))              # near square
    land = {"pad_length": 0.7, "pad_width": 0.3, "pad_center": 1.4}
    assert not _turned(_qfn("LGA-14_3x2.5mm_P0.5mm", 2.5, 3.0, land=land))


def test_every_oblong_no_lead_land_of_the_table_is_named_across_its_left_and_right_rows_first():
    n = 0
    for name, s in SP.packages().items():
        if s.get("package_type") == "qfn" and D.name_facts(name)["body"]:
            n += 1
            assert D._body_turned(s, D.name_facts(name)["body"]) is None, name
    assert n > 40


# ------------------------------------------------------------ one net by name
def _pins(*names):
    return [{"num": str(i + 1), "name": n} for i, n in enumerate(names)]


def test_the_two_ends_of_a_crystal_are_never_one_net():
    for word in ("X'tal", "X\u2019tal", "Xtal", "CRYSTAL", "Crystal unit", "Coil", "Terminal"):
        assert D.same_net_from_pins(_pins(word, "GND", word, "GND")) == [["2", "4"]], word
        assert D.supported_nets(_pins(word, "GND", word, "GND"), [["1", "3"], ["2", "4"]]) == ([["2", "4"]], [["1", "3"]])


def test_real_nets_with_like_names_still_join():
    assert D.same_net_from_pins(_pins("VIN", "GND", "VIN", "SW")) == [["1", "3"]]
    assert D.same_net_from_pins(_pins("COIL_A", "XTAL_GND", "COIL_A", "SW")) == [["1", "3"]]


# ------------------------------------------------------------ through-hole pitch and rings
def _tht(pitch=5.44, d=2.46, drill=1.86, dx=None, name="TO-247-3_Vertical", n=3):
    return {"name": name, "package_type": "custom", "pin_count": n, "pitch": pitch,
            "pad_table": {"unit": "mm", "origin": "pin1", "footprint_origin": "pin1",
                          "default_pad": {"type": "tht", "shape": "circle", "d": d, "drill": drill},
                          "arrays": [{"count": n, "x": 0, "y": 0, "dx": dx or pitch, "dy": 0}]}}


def _pitch_lines(spec):
    out = []
    D.sanity(spec, out)
    return [r for r in out if r.startswith("pitch:")]


def test_a_drilled_rows_own_pitch_may_be_over_5_mm():
    assert not _pitch_lines(_tht())
    assert not _pitch_lines(_tht(7.62, name="X", n=2))


def test_a_pitch_over_5_mm_still_fails_on_smd_pads_another_unit_or_no_drill():
    s = _tht()
    s["pad_table"]["default_pad"] = {"type": "smd", "w": 2, "h": 2}
    assert _pitch_lines(s)
    assert _pitch_lines(_tht(214.0, dx=5.44))                                  # mils beside a mm pad table
    assert _pitch_lines(_tht(214.0))                                           # and mils in both
    assert _pitch_lines(_tht(5.44, dx=2.54))                                   # not the pads' own spacing
    assert _pitch_lines({"name": "X", "package_type": "gullwing", "pin_count": 4, "pitch": 5.44})


def _rings(xs, w=2.46, h=None, drill=1.86, nums=None):
    return {"pads": [{"num": str(n), "x": x, "y": 0.0, "w": w, "h": h or w, "drill": (drill, drill)}
                     for n, x in zip(nums or range(1, 9), xs)]}


def test_the_makers_rings_on_the_packages_holes_are_the_package():
    spec = {"name": "TO-247-3_Vertical"}
    for rep in (_rings((0, 5.44, 10.88)), _rings((-5.44, 0, 5.44)), _rings((5.44, 0, -5.44))):   # drawn from any point
        assert D.std_copper(spec, rep) is None and D.std_pads(spec, rep) is None


def test_other_holes_small_holes_thin_rings_and_a_doubled_pitch_are_not():
    spec = {"name": "TO-247-3_Vertical"}
    far = lambda rep: D.std_copper(spec, rep) or D.std_pads(spec, rep)
    assert far(_rings((0, 10.9, 21.8)))                                        # twice the pitch
    assert far(_rings((0, 2.54, 5.08), w=1.9, drill=1.1))                      # a TO-220's
    assert far(_rings((0, 5.44, 10.88), drill=0.9))                            # a hole no lead goes through
    assert far(_rings((0, 5.44, 10.88), w=2.0, drill=1.86))                    # no ring to solder
    assert not D._same_holes(SP.build("TO-247-3_Vertical")[1]["pads"], _rings((0, 10.88, 5.44))["pads"])   # 2 and 3 swapped


# ------------------------------------------------------------ the pad table's own thermal pad
def _led(role="thermal", num="3", rows=3):
    pads = [{"number": "1", "x": -1.4, "y": 0, "w": .5, "h": 3.3}, {"number": "2", "x": 1.4, "y": 0, "w": .5, "h": 3.3},
            {"number": num, "x": 0, "y": 0, "w": 1.3, "h": 3.3, "role": role}]
    spec = {"name": "LED_X", "package_type": "custom", "pin_count": 2, "pad_table": {"unit": "mm", "pads": pads[:rows]}}
    pins = [{"num": n, "name": m} for n, m in (("1", "CATHODE"), ("2", "ANODE"), ("3", "CENTER PAD"))]
    return spec, {"pins": pins, "pin_table": {"rows": 2}}


def _pin_lines(spec, ext):
    out = []
    D.check_pins(spec, ext, out)
    D.self_check(spec, ext, out)
    return [r for r in out if "footprint [" in r or "missing" in r or "signal pins" in r]


def test_a_pad_table_that_draws_the_thermal_pad_has_a_pad_for_its_pin():
    assert not _pin_lines(*_led())


def test_an_extra_pin_with_no_thermal_pad_of_its_number_is_still_refused():
    assert _pin_lines(*_led(rows=2))                                           # no such pad
    assert _pin_lines(*_led(role="pin"))                                       # a third signal pad, not a thermal one
    assert _pin_lines(*_led(num="4"))                                          # numbered otherwise
    spec, ext = _led()
    ext["pins"].pop()
    assert _pin_lines(spec, ext)                                               # the pad has no pin


# ------------------------------------------------------------ which end of a row is pin 1
def _row(note="pin 1 position in the proposed pad layout (pads not numbered; pin 1 assumed leftmost)", **arr):
    return {"name": "S", "package_type": "custom", "pin_count": 4, "unresolved": [note], "pad_table": {"unit": "mm", "arrays": [
        dict({"count": 4, "x": -1.905, "y": 0, "dx": 1.27, "dy": 0, "first_number": 1, "w": .7, "h": 1.4, "type": "smd"}, **arr)]}}


def test_one_row_of_like_pads_is_the_same_land_from_either_end():
    spec, out = _row(), []
    D.settle_row_end(spec, out)
    assert "unresolved" not in spec and len(out) == 1 and not DR.unread_copper(spec)


def test_the_row_end_note_still_holds_where_it_moves_copper_or_says_more():
    bad = [_row(note="pin 1 position and the order of the pins"), _row(note="pin 1 position (bottom view or top view not stated)"),
           _row(note="pin numbering not given"), _row(note="pin 1 position; pad width not printed"), _row(number_step=2)]
    two = _row()
    two["pad_table"]["arrays"].append({"count": 4, "x": -1.905, "y": 3, "dx": 1.27, "dy": 0, "first_number": 5, "w": .7, "h": 1.4})
    two["pin_count"] = 8
    bad.append(two)                                                             # two rows: pin 1's end is a mirror
    big = _row()
    big["pad_table"]["pads"] = [{"number": "4", "x": 1.905, "y": 0, "w": 1.4, "h": 1.4}]
    big["pad_table"]["arrays"][0]["count"] = 3
    bad.append(big)                                                             # one pad of its own size
    body = _row()
    body["pad_table"]["body"] = {"x1": -3, "y1": -1, "x2": 4, "y2": 1}
    bad.append(body)                                                            # the body fixes a direction
    for spec in bad:
        was = copy.deepcopy(spec)
        D.settle_row_end(spec, [])
        assert spec == was, was


# ------------------------------------------------------------ a neighbour page's table of another outline
def _table(page, d, cases=None):
    return {"page": page, "unit": "mm", "rows": {"D": {"min": None, "nom": d, "max": None, "span": True}},
            **({"cases": cases} if cases else {})}


def _d_line(table, page=14):
    out = []
    D.table_check({"package_type": "gullwing", "terminal_width": {"label": "D", "min": .2, "nom": None, "max": .3, "unit": "mm",
                                                                  "page": page}}, [table], 0, out)
    return [r for r in out if "dimension table" in r]


def test_a_neighbour_pages_table_of_another_case_is_not_compared():
    assert not _d_line(_table(13, 1.965, {13: ["489AA"], 14: ["846B"]}))


def test_the_parts_own_table_and_one_printed_on_the_next_page_still_are():
    assert _d_line(_table(14, 1.965, {13: ["489AA"], 14: ["846B"]}))
    assert _d_line(_table(15, 1.965))                                          # ST: the table under the figure
    assert _d_line(_table(15, 1.965, {14: ["846B"], 15: ["846B"]}))
    assert _d_line(_table(15, 1.965, {14: ["846B"]}))                          # the table's page names no case
    assert DR.case_numbers("CASE 846B\u221203 ISSUE D\nCASE OUTLINE 489AA") == ["489AA", "846B"]
    assert DR.case_numbers("in case 5 of") == []


# ------------------------------------------------------------ a printed pitch range on a three-lead land
SOT23 = SP.build("SOT-23")[0]


def _three(lo, nom, hi):
    spec = {"name": "SOT23", "package_type": "gullwing", "pin_count": 3, "pitch": nom}
    return {"spec": spec, "sidecar": {"dimensions": {"pitch": {"mm": {"min": lo, "nom": nom, "max": hi}}}}}


def _clash(res, land=SOT23, name="SOT-23"):
    return L.read_land_clash(res["spec"], land, name, L.printed_pitch(res))


def test_a_land_pitch_inside_the_drawings_printed_limits_is_no_clash():
    assert _clash(_three(1.78, 1.83, 2.05)) is None and _clash(_three(.89, .915, 1.03)) is None


def test_another_packages_pitch_is_still_a_clash():
    sc70 = SP.build("SOT-323_SC-70")[0]
    assert "pitch" in _clash(_three(1.78, 1.83, 2.05), sc70, "SOT-323_SC-70")
    assert "pitch" in _clash(_three(1.2, 1.3, 1.4))
    assert "pitch" in _clash(_three(1.2, 1.83, 2.05))                          # a range too wide to name a package
    assert "pitch" in _clash(dict(_three(1.78, 1.83, 2.05), sidecar={}))       # the nominal alone, as before
    r = _three(1.78, 1.83, 2.05)
    r["spec"]["pitch"] = 1.3                                                   # not the pitch the range was printed for
    assert "pitch" in _clash(r)


# ------------------------------------------------------------ a switch whose contacts are joined in pairs
def _pads(nums, x=3.975, y=2.25):
    at = ((-x, -y), (x, -y), (-x, y), (x, y))
    return ('(footprint "S" (layer "F.Cu")' + "".join(
        f'(pad "{n}" smd rect (at {a} {b}) (size 1.55 1.3) (layers "F.Cu" "F.Paste" "F.Mask"))' for n, (a, b) in zip(nums, at)) + ")")


def _switch(names=None, same=None, notes=()):
    pins = [{"num": str(i + 1), "name": (names or "1234")[i]} for i in range(4)]
    return {"spec": {"pin_count": 4, **({"same_net": same} if same else {})}, "symbol": {"pins": pins},
            "sidecar": {"notes": list(notes)}, "needs_review": []}


def _confirmed(res, kicad="1122", lib="Button_Switch_SMD:SW_SPST_X"):
    cc = {"status": "self-checked", "checks": []}
    got = L.series_land_check(cc, _pads("1234"), [(lib, _pads(kicad))], L.read_joins(res))
    return got and L.two_contacts(res, got[0], {"1", "2", "3", "4"})


SAID = "Schematic: pins 1-2 are connected together, pins 3-4 connected together; the switch closes between the 1/2 and 3/4 pairs."


def test_a_switch_whose_joined_pads_kicads_land_joins_too_is_confirmed():
    assert "1,2 and 3,4" in _confirmed(_switch(same=[["1", "2"], ["3", "4"]]))
    assert _confirmed(_switch(notes=[SAID]))                                   # the read says it in its notes only
    assert _confirmed(_switch(same=[["1", "3"], ["2", "4"]]), kicad="1212")


def test_joined_the_other_way_not_said_or_named_or_another_kind_is_not():
    assert not _confirmed(_switch(same=[["1", "3"], ["2", "4"]]))
    assert not _confirmed(_switch(same=[["1", "4"], ["2", "3"]]))
    assert not _confirmed(_switch())                                           # the read does not say which are joined
    assert not _confirmed(_switch(notes=["pins 1-3 connected, pins 2-4 connected"]))
    assert not _confirmed(_switch(notes=["pins 1-2 connected when pressed, pins 3-4 connected when pressed"]))
    assert not _confirmed(_switch(names=["A", "2", "3", "4"], same=[["1", "2"], ["3", "4"]]))
    assert not _confirmed(_switch(same=[["1", "2"], ["3", "4"]]), lib="Relay_SMD:X")
    assert not _confirmed(_switch(same=[["1", "2"]]), kicad="1123")             # a third contact
    assert not L.two_contacts(_switch(same=[["1", "2"], ["3", "4"]]), {"checks": [
        {"status": "agreed", "source": "kicad land", "against": "KiCad's Button_Switch_SMD:X", "how": "4 pads"}]}, set("1234"))


def test_a_switch_symbol_of_bare_numbers_says_which_pins_are_one_contact():
    assert L.joins_said(_switch(same=[["1", "3"], ["2", "4"]])) == "pins 1 and 3 are one contact, 2 and 4 the other"
    assert L.joins_said(_switch()) == "" and L.joins_said(_switch(names="ABCD", same=[["1", "3"], ["2", "4"]])) == ""


# ------------------------------------------------------------ paste windows of custom pads
def _window(pts, anchor="rect", size=0.8, extra=""):
    xy = " ".join(f"(xy {a} {b})" for a, b in pts)
    return ('(footprint "W" (layer "F.Cu") (attr smd)' + "".join(
        f'(pad "{n}" smd rect (at {x} 0) (size 0.3 0.3) (layers "F.Cu" "F.Mask" "F.Paste"))' for n, x in ((1, -2), (2, 2))) +
        '(pad "3" smd rect (at 0 0) (size 2 2) (layers "F.Cu" "F.Mask"))'
        f'(pad "" smd custom (at 0 0) (size {size} {size}) (layers "F.Paste") (options (clearance outline) (anchor {anchor}))'
        f'(primitives (gr_poly (pts {xy}) (width 0) (fill yes))))' + extra + ")")


def _paste_diffs(kicad, altium=None):
    d = scratch("ecadlib-land1222-")
    AL.write_pcblib(d / "a.PcbLib", [AL.footprint_from_kicad(altium or kicad)])
    a = P.altium_footprint(AL.read_pcblib(d / "a.PcbLib")[0])
    return [x["msg"] for x in P.compare_footprints(P.kicad_footprint(kicad), a) if x["level"] == "error" and "paste" in x["msg"]]


CUT = [(-.8, -.8), (.8, -.8), (.8, .3), (.3, .8), (-.8, .8)]


def test_a_paste_window_with_a_cut_corner_or_a_round_anchor_is_the_same_on_both_sides():
    assert not _paste_diffs(_window(CUT)) and not _paste_diffs(_window(CUT, "circle"))


def test_a_resized_moved_or_missing_paste_window_is_still_a_difference():
    k = _window(CUT)
    assert _paste_diffs(k, _window([(x * .9, y * .9) for x, y in CUT]))
    assert _paste_diffs(k, _window([(x + .1, y) for x, y in CUT]))
    assert _paste_diffs(k, _window([(-.8, -.8), (.8, -.8), (.8, .8), (-.8, .8)]))                # the corner not cut


# ------------------------------------------------------------ KiCad's crystal land of the size code in the part number
def _xtal(order, w=.85, h=.75, x=.675, y=.525):
    at = ((-x, y), (x, y), (x, -y), (-x, -y))                                  # bottom left, right, top right, left
    return ('(footprint "X" (layer "F.Cu")' + "".join(
        f'(pad "{n}" smd rect (at {a} {b}) (size {w} {h}) (layers "F.Cu" "F.Paste" "F.Mask"))' for n, (a, b) in zip(order, at)) + ")")


def test_the_crystal_land_is_found_by_the_part_numbers_own_size_code():
    assert L.crystal_size_land("NX2016SA-32M-EXS00A", 4) == "Crystal:Crystal_SMD_2016-4Pin_2.0x1.6mm"
    assert L.crystal_size_land("CX3225SB16000D0FLJCC", 4).endswith("Crystal_SMD_3225-4Pin_3.2x2.5mm")
    for mpn, pins in (("NX2016SA", 2), ("ABM8-20.16M", 4), ("ABC-12-32252016", 4), ("NX2016-3225", 4), ("", 4), ("NX20165", 4)):
        assert L.crystal_size_land(mpn, pins) is None, mpn
    assert L.CRYSTAL_SHEET.search("NX2016SA Crystal Units") and not L.CRYSTAL_SHEET.search("Crystal oscillator, TCXO")


def test_a_crystal_numbered_from_the_next_corner_or_mirrored_is_not_its_land():
    kicad = _xtal("1234", .9, .8, .7, .55)
    assert L.upright_fit(_xtal("1234"), kicad) and L.upright_fit(_xtal("3412"), kicad)      # as drawn, half round
    near = _xtal("1234", .8, .8, .65, .55)                                     # nearly a square: lands_agree takes the
    assert L.lands_agree(_xtal("2341"), near)[0] and not L.upright_fit(_xtal("2341"), near)   # quarter turn, this not
    for order in ("2341", "4123", "2143", "4321", "1324"):                     # ground pads and crystal pads change places
        assert not L.upright_fit(_xtal(order), kicad), order
    assert not L.upright_fit(_xtal("1234", x=1.1, y=.85), kicad)               # another size's land
