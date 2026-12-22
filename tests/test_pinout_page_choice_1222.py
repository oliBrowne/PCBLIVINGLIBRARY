"""Which pages the pinout drawing read is sent (ecadlib.pin_drawing.pages, 2026-12-22): for 16 of 76 datasheets the
pages picked by their words had no pinout drawing on them (a ratings table's rows of dots took the page for a table of
contents; the drawing's page had fewer of the words than the pin tables before it). The symbol under check never has a
say in the choice, and an agreement on a changed choice counts only when no other page may draw a pinout.
Plain functions: python3 -m tests.run_all test_pinout_page_choice_1222"""
import inspect
import json
import time

from ecadlib import pin_drawing as PD

NAMES = ["VIN", "EN", "SYNC", "GND", "FB", "COMP", "BOOT", "SWOUT"]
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


SOIC8 = ["SOIC-8"]


def test_the_symbol_has_no_say_in_the_choice():
    assert set(inspect.signature(PD.pages).parameters) == {"data", "part", "budget", "packages", "look"}
    seen, old = {}, PD.pages

    def stop(data, part=None, **k):
        seen.update(k)
        raise RuntimeError("stop")
    PD.pages = stop
    try:
        PD.confirm(None, {"data": b"x", "part": "XY1234"}, {"symbol": {"pins": [{"num": "1", "name": "ZZTOP"}]}}, "other", SOIC8)
    except RuntimeError:
        pass
    finally:
        PD.pages = old
    assert set(seen) == {"packages", "look"} and "ZZTOP" not in repr(vars(seen["look"]))


def test_a_ratings_table_with_rows_of_dots_is_not_a_contents_page():
    data = pdf([plain("Features"), RATINGS + drawn(title="TOP VIEW"), plain("Curves"), OUTLINE])
    assert PD.pages(data, "XY1234") == [4]                               # no pin count: the outline drawing
    assert PD.pages(data, "XY1234", packages=SOIC8) == [2, 4]


def test_a_real_contents_page_is_never_the_drawing():
    toc = [("Contents", 60, 740)] + [(f"{n} pin configuration " + "." * 40 + f" {i + 3}", 60, 700 - 14 * i)
                                     for i, n in enumerate(NAMES)]
    data = pdf([toc, plain("Features"), plain("Curves"), OUTLINE, plain("x"), drawn(title="Pinout")])
    got = PD.pages(data, "XY1234", packages=SOIC8)
    assert 1 not in got and 6 in got, got
    text = lambda page: "\n".join(t for t, _, _ in page)
    assert PD.contents_page(text(toc)) and not PD.contents_page(text(RATINGS))
    assert PD.contents_page("Contents\nPin configuration ............\n5\n")          # the number on its own line


def test_a_choice_that_already_has_the_drawing_is_unchanged():
    """The pages are part of the read's cache key: saved answers stay valid."""
    data = pdf([drawn(), table(), OUTLINE, plain("Notes"), drawn(title="Pin assignment, layout example")])
    assert PD.pages(data, "XY1234", packages=SOIC8) == PD.text_pages(PD._page_list_texts(data), data, "XY1234", packages=SOIC8)[0]
    untitled = pdf([drawn(title="XY1234 pin 1 top view of it"), plain("x"), plain("Pin configuration of another kind")])
    assert 1 in PD.pages(untitled, "XY1234", packages=SOIC8)


def test_no_drawing_leaves_the_choice_unchanged():
    """A pin table's column of numbers is no outline; a circuit that numbers the part's pins is no titled one."""
    for last in (plain("Notes"), drawn(title="Typical Application")):
        data = pdf([plain("Features"), table(), OUTLINE, last])
        assert PD.pages(data, "XY1234", packages=SOIC8) == [2, 3]


def family(*pages):
    """Pages whose words win over the drawings: pin tables naming the package, then the drawings under a bare title."""
    t = [("Table 1. LQFP8 pin assignment, pin 1, top view, package outline XY1234", 60, 720)]
    return pdf([plain("Features"), t, t, t, *pages])


def test_every_variants_drawing_goes_along():
    data = family(drawn(title="Pinout"), drawn(SISTER, title="Pinout"))
    assert PD.pages(data, "XY1234", packages=["LQFP-8"])[1:] == [5, 6]


def test_more_variants_than_pages_leave_the_choice_unchanged():
    data = family(*(drawn(title="Pinout") for _ in range(4)))
    assert PD.pages(data, "XY1234", packages=["LQFP-8"]) == [2, 3, 4]


def test_captions_when_the_drawing_has_no_words():
    cap = lambda s: [("PIN CONFIGURATIONS", 60, 740), (f"Figure 8. {s} Pin Configuration", 60, 400)]
    look = PD.Pages(family(cap("XY1234-4"), cap("XY1234")), "XY1234BSTZ", ["LQFP-8"])
    assert (look.level(5), look.level(6)) == (2, 4)
    assert 6 in PD.pages(look.data, "XY1234BSTZ", packages=["LQFP-8"], look=look)
    look = PD.Pages(pdf([plain("Figure 22. 44-pin LQFP package"), plain("Figure 23. 32-pin LQFP package"),
                         plain("Figure 24. 44-pin QFN package"), plain("Figure 9. 44-pin LQFP package outline dimensions")]),
                    "XY1234", ["LQFP-44_10x10mm_P0.8mm"])
    assert [look.level(p) for p in (1, 2, 3, 4)] == [4, 0, 0, 0]


def test_headings_and_what_is_none():
    for t in ("PIN CONFIGURATIONABSOLUTE MAXIMUM RATINGS", "Terminal Assignments", "Lead Configuration", "5. Pinning information",
              "Figure 3. Pin configuration of the XY1234", "Connection Diagram", "Package/Order Information", "Signal Assignment",
              "pin conFiguraTion"):
        assert PD.titles(t, PD.PIN_TITLE), t
    assert PD.titles("D PACKAGE\u25a1(TOP\u25a1VIEW)", PD.VIEW)
    for t in ("See Pin Configuration and Functions", "the pin configuration is given below", "Table 4. Pin assignment",
              "Connect the output as the Pin Configuration shows on the page before, and keep the loop area as small as can be"):
        assert not PD.titles(t, PD.PIN_TITLE), t


def test_the_pin_count_is_the_packages():
    assert PD.package_counts(["LQFP-64_10x10mm_P0.5mm", "", "SOT-23-5"]) == {64, 5}
    assert PD.package_counts(["SOT-23", "TO-220", None, ""]) == set()


def test_no_pattern_is_slow():
    for s in ("." * 25000, "." * 25000 + "x", ". " * 12000 + "x", "." * 8 + " " * 25000 + "x", "1" * 25000, "Fig 1" + ".1" * 12000,
              "SOP8 " * 100 + "x", "SOP8 SOP14 SOP16 SOP20 SOP24 SOP28 SSOP20 SSOP24 SSOP28 TSSOP20 TSSOP24 QFN32 QFN48 LQFP64",
              "pin" + " -" * 12000, "pin configuration\n" * 2000):
        look = PD.Pages(b"", "XY1234", SOIC8)
        look.texts = [s]
        t = time.time()
        look.level(1), PD.mechanical(s), PD.contents_page(s), PD.titles(s, PD.LOOSE_TITLE)
        assert time.time() - t < 0.5, (s[:30], time.time() - t)


# ---------------- a sister part's symbol, and a read that reports the sister's drawing (the worst case)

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


def held(own, names=SISTER, **k):
    v = ask(family(drawn(names, title="Pinout"), *own), names, **k)
    assert v["status"] == "unchecked", (own, v)
    return v


def test_the_only_pinout_of_the_pdf_confirms():
    v = ask(family(drawn(title="Pinout")), NAMES)
    assert v["status"] == "agreed" and 5 in v["pages"], v


def test_two_drawings_are_no_agreement_whatever_their_names():
    held([drawn(title="Pinout")])
    held([drawn(title="XY1234 in LQFP8")])                               # no title it knows
    held([drawn(["Vin", "Enable", "Sync", "Ground", "Feedback", "Comp", "Boot", "Switch"], title="XY1234")])
    for a, b in (("NC", "Vout"), ("NC", ""), ("OUT", "/OUT"), ("ADJ", "FB")):       # one pin apart
        one = lambda x: [*NAMES[:4], x, *NAMES[5:]]
        held([drawn(one(b), title="XY1234")], one(a))


def test_a_heading_with_no_drawing_in_the_text_is_no_agreement():
    for h in ("D PACKAGE (TOP VIEW)", "Terminal Configuration", "Lead Configuration", "Package/Order Information",
              "XY1234 Top View", "Simplified Outline and Symbol", "Signal Assignment", "Connection Diagram", "Pin Descriptions",
              "5 Pin Configuration and Functions", "Figure 3. Pin configuration of the XY1234"):
        held([plain(h)])
    held([plain("PIN CONFIGURATION")] * 3)                               # (once taken for a running header)
    v = ask(family(drawn(SISTER, title="Pinout") + [("Figure 2. XY1234 Pin Configuration", 60, 300)]), SISTER)
    assert v["status"] == "unchecked" and "more than one pinout heading" in v["why"], v


def test_with_no_pin_count_in_the_packages_name_any_outline_counts():
    v = held([drawn([*NAMES, "PG", "SS"], title="XY1234")], packages=[""])
    assert "page 6" in v["why"], v
    assert PD.any_outlines(PD.page_words(pdf([drawn()]), 1)) and not PD.any_outlines(PD.page_words(pdf([table()]), 1))


def test_a_long_pdf_is_not_searched_to_its_end():
    assert "first 80 pages" in held([*[plain("x")] * 79, drawn(title="Pinout")])["why"]


def test_a_choice_that_did_not_change_is_judged_as_before():
    data = pdf([drawn(title="PIN CONFIGURATION, TOP VIEW"), drawn(SISTER, title="XY1235"), plain("Notes")])
    assert ask(data, NAMES)["status"] == "agreed"


def test_a_search_that_breaks_confirms_nothing():
    old = PD.not_alone

    def broken(*a):
        raise ValueError("no")
    PD.not_alone = broken
    try:
        v = ask(family(drawn(title="Pinout")), NAMES)
    finally:
        PD.not_alone = old
    assert v["status"] == "unchecked" and "could not be searched" in v["why"], v
