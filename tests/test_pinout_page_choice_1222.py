"""Which pages the pinout drawing read is sent (ecadlib.pin_drawing.pages, 2026-12-22): for 14 of the benchmark's 43
drawn pinouts the pages picked by their words had no pinout drawing on them (a ratings table's rows of dots took the
page for a table of contents; the drawing's page had fewer of the words than the pin tables before it).
Plain functions: python3 -m tests.run_all test_pinout_page_choice_1222"""
import json

from ecadlib import pin_drawing as PD

NAMES = ["VIN", "EN", "SYNC", "GND", "FB", "COMP", "BOOT", "SWOUT"]
PINS = [(str(i), n) for i, n in enumerate(NAMES, 1)]
RATINGS = [("Absolute Maximum Ratings", 60, 720), ("VIN, EN " + "." * 40 + "42V", 60, 700),
           ("SWOUT " + "." * 40 + " -0.3V to 45V", 60, 685)]
OUTLINE = [("PACKAGE DESCRIPTION", 60, 720), ("8-Lead Plastic SOIC package outline", 60, 700), ("BOTTOM VIEW", 60, 500),
           ("PIN 1", 60, 480), ("SOIC-8", 60, 460), ("XY1234", 60, 440)]


def pdf(pages):
    """A PDF of the pages, each [(text, x, y)] in 8 pt Helvetica."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(len(pages)))}] >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, words in enumerate(pages):
        esc = lambda t: t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        body = "\n".join(f"BT /F1 8 Tf {x} {y} Td ({esc(t)}) Tj ET" for t, x, y in words)
        objs += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                 f"/Contents {5 + 2 * i} 0 R >>", f"<< /Length {len(body)} >>\nstream\n{body}\nendstream"]
    out, at = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{x:010d} 00000 n \n" for x in at)
    return (out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n").encode("latin-1")


def drawn(names=NAMES, title="PIN CONFIGURATION", x=300, y=600):
    """A two-row outline: 1 .. n/2 down the left side, the rest up the right side, each name outside its number."""
    half, out = len(names) // 2, [(title, x, y + 30)]
    for i, n in enumerate(names):
        left, row = i < half, i if i < half else len(names) - 1 - i
        out += [(str(i + 1), x if left else x + 80, y - 14 * row), (n, x - 45 if left else x + 95, y - 14 * row)]
    return out


def table(names=NAMES):
    return [("Pin Functions, pin descriptions", 60, 720)] + [
        w for i, n in enumerate(names) for w in ((str(i + 1), 60, 690 - 14 * i), (n, 90, 690 - 14 * i))]


def plain(t):
    return [(t, 60, 700)]


def test_a_ratings_table_with_rows_of_dots_is_not_a_contents_page():
    data = pdf([plain("Features"), RATINGS + drawn(title="TOP VIEW"), plain("Curves"), OUTLINE])
    assert PD.pages(data, "XY1234") == [4]                               # by the words alone: the outline drawing
    assert PD.pages(data, "XY1234", packages=["SOIC-8"], pins=PINS) == [2, 4]


def test_a_real_contents_page_is_never_the_drawing():
    toc = [("Contents", 60, 740)] + [(f"{n} pin configuration " + "." * 40 + f" {i + 3}", 60, 700 - 14 * i)
                                     for i, n in enumerate(NAMES)]
    data = pdf([toc, plain("Features"), plain("Curves"), OUTLINE, plain("x"), drawn(title="8-lead SOIC")])
    got = PD.pages(data, "XY1234", pins=PINS)
    assert 1 not in got, got
    assert PD.contents_page("\n".join(t for t, _, _ in toc))
    assert not PD.contents_page("\n".join(t for t, _, _ in RATINGS))


def test_a_choice_that_already_has_the_drawing_is_unchanged():
    """The pages are part of the read's cache key: saved answers stay valid."""
    data = pdf([drawn(), table(), OUTLINE, plain("Notes"), drawn(title="Pin assignment, layout example")])
    before = PD.pages(data, "XY1234", packages=["SOIC-8"])
    assert 1 in before
    assert PD.pages(data, "XY1234", packages=["SOIC-8"], pins=PINS) == before


def test_no_drawing_leaves_the_choice_unchanged():
    data = pdf([plain("Features"), table(), OUTLINE, plain("Notes")])
    assert PD.pages(data, "XY1234", pins=PINS) == PD.pages(data, "XY1234")
    app = drawn(title="Typical Application")                             # a circuit numbers the part's pins too
    data = pdf([plain("Features"), table(), OUTLINE, app])
    assert PD.pages(data, "XY1234", pins=PINS) == PD.pages(data, "XY1234")


def family(*pages):
    """Pages whose words win over the drawings: pin tables naming the package, then the drawings under a bare title."""
    t = [("Table 1. LQFP8 pin assignment, pin 1, top view, package outline XY1234", 60, 720)]
    return pdf([plain("Features"), t, t, t, *pages])


def test_another_variants_drawing_with_the_same_pin_numbers_goes_along():
    other = ["VIN", "EN", "MODE", "GND", "SENSE", "PG", "SS", "SWOUT"]
    data = family(drawn(title="Pinout"), drawn(other, title="Pinout"))
    assert PD.pages(data, "XY1234", packages=["LQFP-8"]) == [2, 3, 4]
    assert {5, 6} <= set(PD.pages(data, "XY1234", packages=["LQFP-8"], pins=PINS))
    # the symbol under check may be the other variant's: this part's own drawing is still shown beside it
    assert {5, 6} <= set(PD.pages(data, "XY1234", packages=["LQFP-8"],
                                  pins=[(str(i), n) for i, n in enumerate(other, 1)]))


def test_more_variants_than_pages_leave_the_choice_unchanged():
    vary = [NAMES] + [[f"{n}{k}" if i in (1, 2) else n for i, n in enumerate(NAMES)] for k in "XYZ"]
    data = family(*(drawn(v, title="Pinout") for v in vary))
    assert PD.pages(data, "XY1234", packages=["LQFP-8"], pins=PINS) == [2, 3, 4]


def test_a_caption_with_the_parts_own_number_when_the_drawing_has_no_words():
    cap = lambda s: [("PIN CONFIGURATIONS", 60, 740), (f"Figure 8. {s} Pin Configuration", 60, 400)]
    text = lambda s: "\n".join(t for t, _, _ in cap(s))
    assert PD.captioned(text("XY1234"), "XY1234") and PD.captioned(text("XY1234"), "XY1234BSTZ")
    assert not PD.captioned(text("XY1234-4"), "XY1234")
    assert not PD.captioned("XY1234 pin configuration", "XY1234")
    data = family(cap("XY1234-4"), cap("XY1234"))
    assert 6 in PD.pages(data, "XY1234", packages=["LQFP-8"], pins=PINS)


def test_a_wide_outline_whose_numbers_are_not_1_to_n():
    """An optocoupler in a 16-lead body with pins left out, drawn as its functional diagram."""
    nums, names = ["1", "2", "3", "6", "7", "8"], ["NC", "ANODE", "CATHODE", "VEE", "VOUT", "VCC"]
    page = [("Functional Diagram", 300, 660)]
    for i, (k, n) in enumerate(zip(nums, names)):
        x, y = (300, 600 - 20 * i) if i < 3 else (408, 600 - 20 * (5 - i))
        page += [(k, x, y), (n, x - 50 if i < 3 else x + 15, y)]
    data = pdf([page, OUTLINE])
    assert PD.pages(data, "XY1234") == [2]
    assert PD.pages(data, "XY1234", pins=list(zip(nums, names))) == [1, 2]


def test_a_pin_tables_column_is_no_outline():
    words = [(t, x, y) for t, x, y in table()[1:]]
    assert PD.drawn_share(words, PINS, PD.pin_words(PINS)) is None
    assert PD.drawn_share(drawn()[1:], PINS, PD.pin_words(PINS)) == 1.0


def test_the_check_gives_the_choice_the_symbols_pins():
    seen, old = {}, PD.pages

    def stop(data, part=None, **k):
        seen.update(k)
        raise RuntimeError("stop")
    PD.pages = stop
    try:
        PD.confirm(None, {"data": b"x", "part": "XY1234"}, {"symbol": {"pins": [{"num": "1", "name": "VIN"}]}}, "other", ["SOIC-8"])
    except RuntimeError:
        pass
    finally:
        PD.pages = old
    assert seen == {"packages": ["SOIC-8"], "pins": [("1", "VIN")]}


# ---------------- the symbol under check must not steer the choice to a drawing that agrees with its own mistake

SISTER = ["VIN", "EN", "MODE", "GND", "SENSE", "PG", "SS", "SWOUT"]           # the family's other part


def ask(data, names, packages=("SOIC-8",)):
    """confirm() on a symbol with these names, the read reporting faithfully the drawing with them (the worst case:
    it took the sister's drawing for the part's)."""
    n = len(names)
    terms = [{"number": str(i + 1), "label": names[i], "side": "left" if i < n // 2 else "right",
              "position": i + 1 if i < n // 2 else n - i} for i in range(n)]
    said = {"pinout_found": True, "package_title": "", "view": "top", "numbers_printed": True, "terminals": terms,
            "connections": [], "notes": "", "embedded_instructions": []}

    class Reader:
        cfg, model = {}, "m"

        def pin_drawing_message(self, *a):
            return {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(said)}]}
    pins = [{"num": str(i), "name": s} for i, s in enumerate(names, 1)]
    return PD.confirm(Reader(), {"data": data, "part": "XY1234"}, {"symbol": {"pins": pins}}, "other", list(packages))


def test_the_right_symbol_is_confirmed_on_the_page_its_names_found():
    v = ask(family(drawn(title="Pinout")), NAMES)
    assert v["status"] == "agreed" and 5 in v["pages"], v


def test_an_untitled_drawing_of_this_part_stops_the_sisters_symbol():
    data = family(drawn(SISTER, title="Pinout"), drawn(title="XY1234 in LQFP8"))
    v = ask(data, SISTER)
    assert 5 in v["pages"] and v["status"] == "unchecked" and "second pinout" in v["why"], v


def test_a_drawing_with_no_words_stops_the_sisters_symbol():
    data = family(drawn(SISTER, title="Pinout"), [("Figure 3. XY1234 Pin Configuration", 60, 400)])
    v = ask(data, SISTER)
    assert v["status"] == "unchecked" and "page 6" in v["why"], v


def test_a_drawing_whose_numbers_are_no_text_stops_the_sisters_symbol():
    names_only = [(n, 100, 500 - 14 * i) for i, n in enumerate(NAMES)] + [("the quick brown fox " * 5, 60, 300 - 9 * i) for i in range(4)]
    data = family(drawn(SISTER, title="Pinout"), [("XY1234 Pin Configuration", 60, 700)] + names_only)
    v = ask(data, SISTER)
    assert v["status"] == "unchecked" and "page 6" in v["why"], v
    # the heading of another package's drawing is no doubt about this one
    other = family(drawn(title="Pinout"), [("Figure 9. XY1234 48-pin QFN pinout diagram", 60, 700)] + names_only)
    assert ask(other, NAMES)["status"] == "agreed"


def test_a_discretes_agreement_must_stand_in_the_text():
    pins = [("1", "G"), ("2", "S"), ("3", "D")]
    data = pdf([plain("Pinning information of the device"), plain("Notes")])
    assert "names by their pin numbers" in PD.rival(data, pins, "mosfet", [1])
    assert PD.rival(data, pins, "other", [1]) is None                        # judge() places an IC's names itself


def test_one_pin_of_another_name_is_a_second_pinout():
    adjustable = [*NAMES[:4], "NC", *NAMES[5:]]                              # the fixed version's pin 5 is no FB
    for title in ("Pinout", "Fixed output"):
        v = ask(family(drawn(adjustable, title="Pinout"), drawn(title=title)), adjustable)
        assert v["status"] == "unchecked", (title, v)
    assert PD.rival(family(drawn(adjustable), drawn()), [(str(i), s) for i, s in enumerate(adjustable, 1)])


def test_both_drawings_sent_are_no_agreement_either():
    data = family(drawn(title="Pinout"), drawn(SISTER, title="Pinout"))
    for names in (NAMES, SISTER):
        v = ask(data, names)
        assert {5, 6} <= set(v["pages"]) and v["status"] == "unchecked", v


def test_the_parts_own_circuit_and_a_running_header_are_no_second_pinout():
    head = [("Pinout", 60, 760)]
    data = family(head + drawn(title="Pinout diagram"), head + drawn(title="Typical Application"), head + table(),
                  head + plain("Notes"))
    v = ask(data, NAMES)
    assert v["status"] == "agreed", v


def test_a_choice_the_names_did_not_change_is_judged_as_before():
    data = pdf([drawn(title="PIN CONFIGURATION, TOP VIEW"), drawn(SISTER, title="XY1235"), plain("Notes")])
    assert PD.pages(data, "XY1234", pins=PINS) == PD.pages(data, "XY1234")
    assert ask(data, NAMES)["status"] == "agreed"


def test_a_search_that_breaks_confirms_nothing():
    old = PD.rival

    def broken(*a):
        raise ValueError("no")
    PD.rival = broken
    try:
        v = ask(family(drawn(title="Pinout")), NAMES)
    finally:
        PD.rival = old
    assert v["status"] == "unchecked" and "could not be searched" in v["why"], v
