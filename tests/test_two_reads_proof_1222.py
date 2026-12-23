"""PR 475 attack (2026-12-22): a second model's agreement must not cover a swapped + / - pair, half a pin name, or a
size both reads made up."""
from ecadlib import two_reads as T
from tests.test_two_reads_1222 import ROW, SOT, read, status

AC = [("1", "+"), ("2", "~"), ("3", "~"), ("4", "-")]


def both(x, y):
    a = [("1", x), ("2", "CLK"), ("3", "GND")]
    b = [("1", y), ("2", "CLK"), ("3", "GND")]
    return status(read("a", SOT, a), read("b", SOT, b))


def test_plus_and_minus_in_brackets_swapped_by_one_read_disagree():     # AD7124-4BRUZ pins 12 and 13
    for plus, minus in (("REFIN1(+)", "REFIN1(\u2212)"), ("IN1 (+)", "IN1 (-)"), ("OUT (P)", "OUT (N)")):
        right, wrong = [("1", plus), ("2", minus), ("3", "GND")], [("1", minus), ("2", plus), ("3", "GND")]
        assert status(read("a", SOT, wrong), read("b", SOT, right)) == "disagreed", plus
        assert status(read("a", SOT, right), read("b", SOT, wrong)) == "disagreed", plus


def test_a_function_only_the_first_read_gives_is_not_confirmed():       # ISL8117FVEZ pin 10: the sheet says LGATE/OCS
    assert both("LGATE/PGOOD", "LGATE") == "disagreed"
    assert both("DO (IO1)", "DO (IO2)") == "disagreed"
    assert both("VDD (IO)", "VDD (CORE)") == "disagreed"
    assert both("PA9", "PA11 [PA9]") == "disagreed"                     # STM32G071: the pin is PA11


def test_the_same_name_in_other_words_still_agrees():
    for x, y in (("LGATE", "LGATE/OCS"), ("LGATE/OCS", "LGATE/ OCS"), ("VCC_5V", "VCC5V"), ("REFIN1(\u2212)", "REFIN1(-)"),
                 ("K", "cathode (K)"), ("SGND/EPAD", "SGND")):
        assert both(x, y) == "agreed", (x, y)


def test_names_the_second_review_got_through():
    port = lambda a, b: [("1", a), ("2", b), ("3", "GND")]
    assert status(read("a", SOT, port("P1_10", "P11_0")), read("b", SOT, port("P11_0", "P1_10"))) == "disagreed"
    assert status(read("a", SOT, port("IN \u2010", "IN +")), read("b", SOT, port("IN +", "IN \u2010"))) == "disagreed"
    assert not T.told_alike("EP (VIN)", "EP") and not T.told_alike("GND", "EP")
    for x, y in (("EN", "ENABLE"), ("GND", "GROUND"), ("NC", "NO CONNECT"), ("INA-", "-INA"), ("PA0/WKUP", "PA0-WKUP"),
                 ("GND/HEATSINK", "GND")):
        assert T.told_alike(x, y), (x, y)


def table(lead=None, body=(22, 7), n=4, **k):
    spec = {"name": "X", "package_type": "connector", "pin_count": n, "pitch": 5.0,
            "body_length": {"nom": body[0]}, "body_width": {"nom": body[1]}, "pad_table": dict({"unit": "mm", "y_axis": "up"}, **k)}
    return dict(spec, terminal_width=lead) if lead else spec


def row(d, drill, n=4, step=5.0, **k):
    return table(default_pad={"type": "tht", "d": d, "drill": drill}, pads=[{"number": str(i + 1), "x": i * step, "y": 0} for i in range(n)], **k)


def why(spec, pages):
    from ecadlib import footprint_gen as F
    return T.sizes_not_printed(spec, pages, F.build(spec)[0])


OUTLINE = "Case Style KBU 0.700 (17.8) 0.052 (1.3) 0.048 (1.2) DIA. 0.197 (5.0) MAX."


def test_a_size_the_sheet_does_not_print_is_a_guess_whatever_the_notes_say():       # KBU4A
    lead = {"min": 1.2, "max": 1.3}
    sheet = {1: "Units mounted on a 2.0 x 1.6 plate. INPUT VOLTAGE 2.5 3.0 4.0 1.7 5.0", 3: OUTLINE}
    for d, drill in ((3.0, 1.7), (2.0, 1.6), (2.5, 1.5)):
        said = why(row(d, drill, lead=lead), sheet)
        assert said, (d, drill)
        a, b = (dict(read(m, ROW, AC, ["Four leads."]), sizes=said) for m in "ab")
        assert T.judge(a, b)["status"] == "unchecked"
    assert why(row(3.0, 1.7, lead=lead), {}) and why(row(3.0, 1.7, lead=lead), None)         # a picture proves nothing either
    assert not why(row(3.0, 1.7, lead=lead), {3: "Recommended PCB layout: 1.7 hole, 3.0 pad, pitch 5.0"})
    assert status(read("a"), {k: v for k, v in read("b").items() if k != "sizes"}) == "unchecked"


def test_a_hole_its_lead_does_not_pass_is_refused_though_the_number_is_printed():
    page = {1: "PCB layout 2.5 1.25 1.2 5.0"}
    assert "hole" in why(row(2.5, 1.2, lead={"min": 1.2, "max": 1.3}), page)
    assert "hole" in why(row(2.5, 1.25, lead={"nom": 1.2, "tol": 0.1}), page)
    assert not why(row(2.5, 1.25, lead={"nom": 1.0}), page)


def test_arrays_polygons_and_headers_are_looked_up_too():
    arr = table(arrays=[{"count": 4, "x": 0, "y": 0, "dx": 5.0, "type": "tht", "d": 1.4, "drill": 0.9}])
    assert why(arr, {}) and why(arr, {1: "PCB layout 5.0 1.4"}) and not why(arr, {1: "PCB layout 5.0 1.4 0.9"})
    poly = [{"number": str(i + 1), "x": i * 5.0, "y": 0, "polygon": [{"x": i * 5.0 + a, "y": b} for a, b in ((-.7, -1), (.7, -1), (.7, 1), (-.7, 1))]}
            for i in range(4)]
    assert "polygon" in why(table(pads=poly), {1: "PCB layout 5.0 1.4 2.0"})
    head = {"name": "H", "package_type": "pin_header", "rows": 4, "cols": 1, "pitch": 2.54, "pin_count": 4, "drill": 0.77,
            "land_diameter": 1.33, "terminal_width": {"nom": 0.64}}
    assert why(head, {}) and why(head, {1: "PCB layout 2.54 1.02"}) and not why(head, {1: "PCB layout 2.54 0.77 1.33"})


SOIC = {"name": "S", "package_type": "gullwing", "pin_count": 8, "pitch": 1.27, "body_length": {"min": 4.8, "max": 5.0},
        "body_width": {"min": 3.8, "max": 4.0}, "lead_span": {"min": 5.8, "max": 6.2}, "terminal_length": {"min": 0.4, "max": 1.27},
        "terminal_width": {"min": 0.31, "max": 0.51}}


def test_where_the_pads_stand_must_be_printed_too():
    land = lambda c: dict(SOIC, land={"pad_length": 1.55, "pad_width": 0.6, "pad_center": c})
    page = {4: "LAND PATTERN EXAMPLE 8X (1.55) 8X (0.6) 6X (1.27) (5.4)"}
    assert not why(land(2.7), page)
    assert "4.7" in why(land(2.35), page)
    assert why(land(2.7), {4: "ELECTRICAL 1.55 0.6 1.27 5.4"})                      # not a page that shows a pad layout
    assert why(land(2.7), {4: "LAND PATTERN EXAMPLE (1.55) (0.6)", 5: "1.27 5.4"})   # not one page
    gap = dict(SOIC, land={"pad_length": 1.1, "pad_width": 0.3, "pad_outer_span": 5.0, "pad_inner_gap": 2.8, "pad_center": 1.95})
    assert not why(gap, {6: "Footprint information 5,000 2,800 0,300 1,270"})        # the length lies between two edges
    both = dict(SOIC, land={"pad_length": 1.3, "pad_width": 0.45, "pad_center": 2.7})
    assert not why(both, {9: "Land pattern C1 5.35 5.45 X1 0.40 0.50 Y1 1.25 1.35 E 1.27"})     # the middles


def test_a_land_worked_out_from_the_body_needs_the_body_printed():
    page = "Package outline dimensions 4.8 5.0 3.8 4.0 5.8 6.2 0.4 1.27 0.31 0.51"
    assert not why(SOIC, {7: page})
    assert why(SOIC, {}) and "5.8" in why(SOIC, {7: page.replace("5.8 6.2", "")})
    assert not why(dict(SOIC, lead_span={"min": 5.8, "nom": 6.0, "max": 6.2}), {7: page.replace("5.8 6.2", "6.0 \u00b1 0.2")})


def test_what_the_third_look_got_through():
    from ecadlib import footprint_gen as F
    wide = dict(SOIC, lead_span={"min": 5.0, "max": 7.0})
    page = "Package outline dimensions 4.8 5.0 3.8 4.0 5.8 6.0 6.2 0.4 1.27 0.31 0.51"
    assert why(wide, {7: page.replace("4.8 5.0", "4.9 \u00b1 0.1")}) and why(dict(SOIC, lead_span={"nom": 6.0, "tol": 1.0}), {7: page})
    assert why(SOIC, {7: page.replace("Package outline dimensions", "Electrical")})          # any page's numbers
    land = dict(SOIC, land={"pad_length": 1.55, "pad_width": 0.6, "pad_center": 2.7})
    assert why(land, {1: "Small footprint SOIC-8. Supply 2.7 to 5.4 V, 0.6 mA, 1.55 V threshold, 1.27 MHz"})
    off = dict(SOIC, body_length={"nom": 4.9}, land={"pad_length": 1.55, "pad_width": 0.6, "pad_center": 2.45})
    assert why(off, {1: "LAND PATTERN 1.55 0.6 1.27 5.4 body 4.9"})                          # the body's side is no spacing
    head = {"name": "H", "package_type": "pin_header", "rows": 4, "cols": 1, "pitch": 2.54, "pin_count": 4}
    assert "usual" in why(head, {1: "Outline dimensions 2.54"})
    two = lambda y: row(1.6, 0.8, n=1) | {"pin_count": 2, "pad_table": {"unit": "mm", "y_axis": "up", "default_pad": {"type": "tht", "d": 1.6, "drill": 0.8},
                                          "pads": [{"number": "1", "x": 0, "y": 0}, {"number": "2", "x": y, "y": 0}]}}
    build = lambda y, text: T.sizes_not_printed(two(y), {1: text}, F.build(two(y))[0], dip=True)
    assert not build(7.62, "Mechanical dimensions 7.62 2.54") and "10.16" in build(10.16, "Mechanical dimensions 7.62 2.54")


def test_a_mask_only_one_read_gives_disagrees():
    a = dict(read("a"), mask={"ep_mask_across": 1.2})
    assert status(a, read("b")) == "disagreed" and status(a, dict(read("b"), mask={"ep_mask_across": 1.2})) == "agreed"


def test_what_is_no_size():
    assert T._printed("current(1)(2), pins 1,2 and 3,4; \u00b10.05 note 7") == []
    assert T._printed("0,8 5,000 1.27 2 mm .035") == [0.8, 5.0, 1.27, 2.0, 0.035]
